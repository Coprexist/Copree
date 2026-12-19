/**
 * 旋转图标：圆角方框 + 左上角弯箭头。
 *
 * 图片预览的旋转按钮使用这颗图标。方框与箭头连成圆角路径，避免方框断口与箭头分离后看起来像刷新。
 * 重置视图使用 `Scan`（四角取景框），两颗图标的轮廓不同。
 */
interface RotateSquareIconProps {
  size?: number
  className?: string
}

export default function RotateSquareIcon({ size = 16, className }: RotateSquareIconProps) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 24 24"
      width={size}
      height={size}
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
    >
      <path d="M9.6 2L12 4.25L9.6 6.5" />
      <path d="M12 4.25H5.6C4.7164 4.25 4 4.92 4 5.75V9" />
      <path d="M9 20V13C9 11.9 9.8954 11 11 11H18C19.1046 11 20 11.9 20 13V20C20 21.1 19.1046 22 18 22H11C9.8954 22 9 21.1 9 20Z" />
    </svg>
  )
}
