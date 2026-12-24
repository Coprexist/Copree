"""附件原图、文档页图与内嵌图片（attachment_render 的共享服务）。

- 图片附件：返回原图；格式不在视觉接口支持范围内时转为 PNG；
- 页图：PDF 直接用 PyMuPDF 渲染；Office 文档先经 LibreOffice 组件导出 PDF，再渲染指定页；
- 内嵌图片：按 ``document_meta.images`` 的 id 从源文件提取，格式不在视觉接口支持范围内时转 PNG；
- 缓存：Office 导出的 PDF 按文件标识缓存在 ``$DATA_DIR/derived/office/{file_id}/``，
  源文件覆盖或删除时清理；每次最多返回 4 张图片，页图长边不超过 1600 px。
"""
from __future__ import annotations

import base64
import io
import json
import logging
import os
import shutil
import tempfile
import uuid
import zipfile
from pathlib import Path

from app.config import settings

logger = logging.getLogger(__name__)

MAX_RENDER_IMAGES = 4
MAX_PAGE_EDGE_PX = 1600
RENDER_CACHE_VERSION = 1


class DocumentRenderError(ValueError):
    """页码、图片 id 或渲染条件不满足；message 可直接展示给模型。"""


def derived_dir(file_id: int, *, data_dir: str | os.PathLike | None = None) -> Path:
    base = Path(data_dir) if data_dir is not None else Path(settings.data_dir)
    return base / "derived" / "office" / str(int(file_id))


def clear_render_cache(file_id: int | None, *, data_dir: str | os.PathLike | None = None) -> None:
    if not file_id:
        return
    shutil.rmtree(derived_dir(int(file_id), data_dir=data_dir), ignore_errors=True)


def parse_page_selection(spec, total_pages: int | None = None) -> list[int]:
    """页码参数 → 升序去重的 1 起页码列表；格式错误或越界抛 DocumentRenderError。"""
    if spec is None:
        return []
    if isinstance(spec, bool):
        raise DocumentRenderError("pages 必须是页码或页码区间")
    if isinstance(spec, int):
        tokens: list = [spec]
    elif isinstance(spec, str):
        raw = spec.replace("，", ",").strip()
        tokens = [part.strip() for part in raw.split(",") if part.strip()]
    elif isinstance(spec, (list, tuple)):
        tokens = list(spec)
    else:
        raise DocumentRenderError("pages 必须是页码、区间或页码数组")
    if not tokens:
        raise DocumentRenderError("pages 不能为空")
    pages: list[int] = []
    for token in tokens:
        if isinstance(token, bool):
            raise DocumentRenderError("页码必须是正整数")
        if isinstance(token, int):
            pages.append(token)
            continue
        text = str(token).strip()
        if text.isdigit():
            pages.append(int(text))
            continue
        if "-" in text:
            parts = text.split("-")
            if len(parts) != 2 or not parts[0].strip().isdigit() or not parts[1].strip().isdigit():
                raise DocumentRenderError(f"页码区间无效：{text}")
            start, end = int(parts[0].strip()), int(parts[1].strip())
            if start > end:
                raise DocumentRenderError(f"页码区间无效：{text}")
            if end - start + 1 > 200:
                raise DocumentRenderError(f"页码区间过大：{text}")
            pages.extend(range(start, end + 1))
            continue
        raise DocumentRenderError(f"页码无效：{token!r}")
    if not pages:
        raise DocumentRenderError("请给出至少一个页码")
    if any(page < 1 for page in pages):
        raise DocumentRenderError("页码从 1 起")
    if total_pages is not None:
        invalid = sorted({page for page in pages if page > total_pages})
        if invalid:
            raise DocumentRenderError(
                f"页码超出范围（共 {total_pages} 页）：" + "、".join(str(p) for p in invalid)
            )
    return sorted(set(pages))


def parse_image_selection(spec, image_ids: list[str]) -> list[str]:
    """图片 id 参数 → 去重的 id 列表；格式错误或未知 id 抛 DocumentRenderError。"""
    if spec is None:
        return []
    if isinstance(spec, str):
        tokens = [part.strip() for part in spec.replace("，", ",").split(",") if part.strip()]
    elif isinstance(spec, (list, tuple)):
        tokens = [str(item).strip() for item in spec if str(item).strip()]
    else:
        raise DocumentRenderError("images 必须是图片 id 或 id 数组")
    if not tokens:
        raise DocumentRenderError("images 不能为空")
    available = list(image_ids)
    known = set(available)
    selected: list[str] = []
    for token in tokens:
        if token not in known:
            hint = "、".join(available[:20]) or "无"
            raise DocumentRenderError(f"图片 id 不存在：{token}；可用图片：{hint}")
        if token not in selected:
            selected.append(token)
    return selected


def _physical_path(att: dict, data_dir: str) -> str:
    rel = str(att.get("path") or "")
    if not rel:
        raise DocumentRenderError("附件缺少文件路径")
    physical = rel if os.path.isabs(rel) else os.path.join(data_dir, rel)
    if not os.path.isfile(physical):
        raise DocumentRenderError("文件不存在或无法访问")
    return physical


def _data_url(blob: bytes, mime: str) -> str:
    return f"data:{mime};base64," + base64.b64encode(blob).decode("ascii")


def _to_visual_image(blob: bytes, mime: str, label: str) -> tuple[bytes, str]:
    """把图片转成视觉接口接受的格式；无法转换时抛出带原因的错误。"""
    from app.utils.multimodal import VISION_MIMES

    normalized = str(mime or "").split(";")[0].strip().lower()
    if normalized in VISION_MIMES:
        return blob, normalized
    if normalized == "image/jpg":
        return blob, "image/jpeg"
    try:
        from PIL import Image

        with Image.open(io.BytesIO(blob)) as image:
            if image.mode not in ("RGB", "RGBA"):
                image = image.convert("RGBA")
            out = io.BytesIO()
            image.save(out, format="PNG")
            return out.getvalue(), "image/png"
    except Exception as e:  # noqa: BLE001
        raise DocumentRenderError(
            f"{label} 的图片格式（{normalized or '未知'}）无法转换为可查看的图片"
        ) from e


def _pdf_page_count(pdf_bytes: bytes) -> int:
    import fitz

    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        return int(doc.page_count)


def render_pdf_pages(pdf_bytes: bytes, pages: list[int]) -> list[tuple[int, bytes]]:
    """把 PDF 的指定页渲染成 PNG，长边不超过 MAX_PAGE_EDGE_PX。"""
    import fitz

    out: list[tuple[int, bytes]] = []
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        for page_no in pages:
            if page_no < 1 or page_no > doc.page_count:
                raise DocumentRenderError(f"页码超出范围（共 {doc.page_count} 页）：{page_no}")
            page = doc[page_no - 1]
            rect = page.rect
            longest = max(float(rect.width), float(rect.height), 1.0)
            scale = min(2.0, MAX_PAGE_EDGE_PX / longest)
            if scale <= 0:
                scale = 1.0
            pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
            out.append((page_no, pix.tobytes("png")))
    return out


async def _pdf_bytes_for(
    physical: str, *, file_id: int | None, data_dir: str, meta: dict,
    engine=None,
) -> bytes:
    """PDF 源直接读字节；Office 文档经组件导出 PDF，并按文件标识缓存。"""
    fmt = str(meta.get("format") or "")
    if fmt == "pdf" and not meta.get("source_format"):
        return Path(physical).read_bytes()

    cache: Path | None = None
    if file_id:
        cache = derived_dir(int(file_id), data_dir=data_dir)
        try:
            stat = os.stat(physical)
            signature = {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns,
                         "version": RENDER_CACHE_VERSION}
            meta_path = cache / "meta.json"
            pdf_path = cache / "document.pdf"
            if meta_path.is_file() and pdf_path.is_file():
                saved = json.loads(meta_path.read_text(encoding="utf-8"))
                if saved == signature:
                    return pdf_path.read_bytes()
        except (OSError, ValueError):
            cache = cache

    from app.services.content import office_engine

    try:
        payload = await office_engine.convert_document(
            physical, target="pdf", engine=engine, data_dir=data_dir,
        )
    except office_engine.OfficeEngineError as e:
        raise DocumentRenderError(str(e)) from e

    if cache is not None:
        try:
            cache.mkdir(parents=True, exist_ok=True)
            stat = os.stat(physical)
            signature = {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns,
                         "version": RENDER_CACHE_VERSION}
            tmp = cache / f".document.{uuid.uuid4().hex[:8]}.pdf"
            tmp.write_bytes(payload)
            tmp.replace(cache / "document.pdf")
            (cache / "meta.json").write_text(json.dumps(signature), encoding="utf-8")
        except OSError as e:
            logger.warning("页图缓存写入失败（非致命）：%s", e)
    return payload


def _extract_image_from_file(physical: str, fmt: str, image_meta: dict) -> tuple[bytes, str]:
    image_id = str(image_meta.get("id") or "")
    if fmt == "docx":
        member = str(image_meta.get("path") or "").lstrip("/")
        if not member or ".." in Path(member).parts:
            raise DocumentRenderError(f"图片 {image_id} 缺少可用的文件路径")
        try:
            with zipfile.ZipFile(physical) as zf:
                blob = zf.read(member)
        except KeyError as e:
            raise DocumentRenderError(f"图片 {image_id} 不在文档里") from e
        return _to_visual_image(blob, str(image_meta.get("mime") or ""), f"图片 {image_id}")
    if fmt == "pptx":
        from app.services.content.document_text import _iter_shapes
        from pptx import Presentation
        from pptx.shapes.picture import Picture

        target_order = int(image_meta.get("order") or 0)
        order = 0
        prs = Presentation(physical)
        for slide in prs.slides:
            for shape in _iter_shapes(slide.shapes):
                if not isinstance(shape, Picture):
                    continue
                order += 1
                if order == target_order:
                    try:
                        blob = shape.image.blob
                    except Exception as e:  # noqa: BLE001
                        raise DocumentRenderError(f"图片 {image_id} 无法读取") from e
                    return _to_visual_image(
                        blob, str(image_meta.get("mime") or ""), f"图片 {image_id}",
                    )
        raise DocumentRenderError(f"图片 {image_id} 不在文档里")
    if fmt == "xlsx":
        from openpyxl import load_workbook

        sheet_name = str(image_meta.get("sheet") or "")
        index = int(image_meta.get("sheet_index") or 0)
        wb = load_workbook(physical, data_only=True)
        try:
            if sheet_name not in wb.sheetnames:
                raise DocumentRenderError(f"图片 {image_id} 所在工作表不存在")
            images = list(getattr(wb[sheet_name], "_images", []) or [])
            if index >= len(images):
                raise DocumentRenderError(f"图片 {image_id} 不在文档里")
            try:
                blob = images[index]._data()  # noqa: SLF001
            except Exception as e:  # noqa: BLE001
                raise DocumentRenderError(f"图片 {image_id} 无法读取") from e
            return _to_visual_image(
                blob, str(image_meta.get("mime") or ""), f"图片 {image_id}",
            )
        finally:
            wb.close()
    if fmt == "pdf":
        import fitz

        xref = int(image_meta.get("xref") or 0)
        with fitz.open(physical) as doc:
            try:
                extracted = doc.extract_image(xref)
            except Exception as e:  # noqa: BLE001
                raise DocumentRenderError(f"图片 {image_id} 无法提取") from e
        if not extracted or not extracted.get("image"):
            raise DocumentRenderError(f"图片 {image_id} 无法提取")
        ext = str(extracted.get("ext") or "png").lower()
        mime = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext}"
        return _to_visual_image(extracted["image"], mime, f"图片 {image_id}")
    raise DocumentRenderError("当前格式不支持查看内嵌图片")


async def _extract_embedded_image_async(
    physical: str, *, meta: dict, image_meta: dict, data_dir: str, engine=None,
) -> tuple[bytes, str]:
    """提取内嵌图片；旧格式先经组件转换为新格式，再按转换后的文件提取。"""
    fmt = str(meta.get("format") or "")
    if not meta.get("source_format"):
        return _extract_image_from_file(physical, fmt, image_meta)
    from app.services.content import office_engine

    try:
        payload = await office_engine.convert_document(
            physical, target=fmt, engine=engine, data_dir=data_dir,
        )
    except office_engine.OfficeEngineError as e:
        raise DocumentRenderError(str(e)) from e
    with tempfile.TemporaryDirectory(prefix="copree-render-") as tmp:
        converted = os.path.join(tmp, f"converted.{fmt}")
        with open(converted, "wb") as handle:
            handle.write(payload)
        return _extract_image_from_file(converted, fmt, image_meta)


async def attachment_render_payload(
    db, att: dict, *, pages=None, images=None,
    data_dir: str | os.PathLike | None = None, engine=None,
) -> dict:
    """渲染图片原图、指定页或内嵌图片，返回工具结果（images 数组由调用方转为附图）。"""
    from app.services.content.document_text import MAX_SOURCE_BYTES, document_text_for
    from app.utils.multimodal import file_id_of, is_image

    base = str(data_dir if data_dir is not None else settings.data_dir)
    fid = file_id_of(att)
    name = str(att.get("name") or att.get("path") or "文档")
    if is_image(att):
        if pages is not None or images is not None:
            raise DocumentRenderError("图片附件没有页码或内嵌图片；不传 pages 与 images 即返回原图")
        physical = _physical_path(att, base)
        try:
            size = os.path.getsize(physical)
        except OSError as e:
            raise DocumentRenderError("文件不存在或无法访问") from e
        if size > MAX_SOURCE_BYTES:
            limit_mb = MAX_SOURCE_BYTES // (1024 * 1024)
            raise DocumentRenderError(f"图片过大（上限 {limit_mb} MB）")
        try:
            with open(physical, "rb") as handle:
                blob = handle.read()
        except OSError as e:
            raise DocumentRenderError("读取图片失败") from e
        blob, mime = _to_visual_image(blob, att.get("mime_type"), f"图片 {name}")
        return {
            "success": True,
            "file_id": fid,
            "name": name,
            "kind": "attachment",
            "image_ids": ["original"],
            "images": [{
                "id": "original",
                "url": _data_url(blob, mime),
                "label": f"图片 {name}",
            }],
            "note": f"已返回图片 {name} 的原图；图片作为附图发送。",
        }
    physical = _physical_path(att, base)
    result = await document_text_for(
        db, fid, name=name, mime_type=att.get("mime_type"),
        path=att.get("path"), data_dir=base,
    )
    if result.status == "needs_component":
        raise DocumentRenderError(result.error or "需要安装文档处理组件")
    if result.status != "ok":
        raise DocumentRenderError(result.error or "无法读取文档")
    meta = result.meta or {}
    image_meta = [item for item in (meta.get("images") or []) if isinstance(item, dict)]
    image_ids = [str(item.get("id") or "") for item in image_meta if item.get("id")]

    if pages is not None and images is not None:
        raise DocumentRenderError("pages 与 images 只能指定一种")
    if pages is None and images is None:
        page_count = meta.get("pages") or meta.get("slides")
        return {
            "success": True,
            "file_id": fid,
            "name": name,
            "kind": "info",
            "page_count": page_count,
            "image_list": [
                {
                    "id": item.get("id"),
                    "page": item.get("page"),
                    "sheet": item.get("sheet"),
                    "width": item.get("width"),
                    "height": item.get("height"),
                }
                for item in image_meta
            ],
            "image_ids": image_ids,
            "note": (
                "未指定 pages 或 images：传 pages（如 \"1\" 或 \"1-3\"）渲染整页截图，"
                "传 images（如 [\"img_1\"]）查看内嵌图片；一次最多返回 "
                f"{MAX_RENDER_IMAGES} 张。只要文字用 attachment_read，不消耗视觉 token。"
            ),
        }

    if pages is not None:
        selection = parse_page_selection(pages)
        if len(selection) > MAX_RENDER_IMAGES:
            raise DocumentRenderError(
                f"一次最多返回 {MAX_RENDER_IMAGES} 张图片；请分批指定页码，本次要求了 {len(selection)} 页"
            )
        pdf_bytes = await _pdf_bytes_for(
            physical, file_id=fid, data_dir=base, meta=meta, engine=engine,
        )
        total_pages = _pdf_page_count(pdf_bytes)
        selection = parse_page_selection(selection, total_pages)
        rendered = render_pdf_pages(pdf_bytes, selection)
        items = []
        for page_no, png in rendered:
            image_id = f"page_{page_no}"
            items.append({
                "id": image_id,
                "url": _data_url(png, "image/png"),
                "label": f"文档 {name} 第 {page_no} 页（{image_id}）",
            })
        return {
            "success": True,
            "file_id": fid,
            "name": name,
            "kind": "pages",
            "page_count": total_pages,
            "image_ids": [item["id"] for item in items],
            "images": items,
            "note": (
                f"已返回 {len(items)} 张页面截图：{'、'.join(item['id'] for item in items)}；"
                f"文档共 {total_pages} 页。图片作为附图发送；只要文字用 attachment_read(file_id={fid})。"
            ),
        }

    selected = parse_image_selection(images, image_ids)
    if len(selected) > MAX_RENDER_IMAGES:
        raise DocumentRenderError(
            f"一次最多返回 {MAX_RENDER_IMAGES} 张图片；请分批指定图片 id，本次要求了 {len(selected)} 个"
        )
    by_id = {str(item.get("id")): item for item in image_meta}
    items = []
    for image_id in selected:
        blob, mime = await _extract_embedded_image_async(
            physical, meta=meta, image_meta=by_id[image_id], data_dir=base, engine=engine,
        )
        items.append({
            "id": image_id,
            "url": _data_url(blob, mime),
            "label": f"文档 {name} 图片 {image_id}",
        })
    return {
        "success": True,
        "file_id": fid,
        "name": name,
        "kind": "images",
        "image_ids": selected,
        "images": items,
        "note": (
            f"已返回 {len(items)} 张内嵌图片：{'、'.join(selected)}；图片作为附图发送；"
            f"只要文字用 attachment_read(file_id={fid})。"
        ),
    }
