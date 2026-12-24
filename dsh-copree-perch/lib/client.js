// SPDX-License-Identifier: MIT
// 由 scripts/build.mjs 生成：client.tsx 的模块体 + __ModuleLoader__ 注册壳。
window.__ModuleLoader__.load({ id: "dsh-copree-perch", factory: (require) => {
var module = { exports: {} };
"use strict";
var __defProp = Object.defineProperty;
var __getOwnPropDesc = Object.getOwnPropertyDescriptor;
var __getOwnPropNames = Object.getOwnPropertyNames;
var __hasOwnProp = Object.prototype.hasOwnProperty;
var __export = (target, all) => {
  for (var name in all)
    __defProp(target, name, { get: all[name], enumerable: true });
};
var __copyProps = (to, from, except, desc) => {
  if (from && typeof from === "object" || typeof from === "function") {
    for (let key of __getOwnPropNames(from))
      if (!__hasOwnProp.call(to, key) && key !== except)
        __defProp(to, key, { get: () => from[key], enumerable: !(desc = __getOwnPropDesc(from, key)) || desc.enumerable });
  }
  return to;
};
var __toCommonJS = (mod) => __copyProps(__defProp({}, "__esModule", { value: true }), mod);

// src/client.tsx
var client_exports = {};
__export(client_exports, {
  apply: () => apply,
  inject: () => inject
});
module.exports = __toCommonJS(client_exports);
var import_react3 = require("react");

// src/css-inject.ts
var PLUGIN_ID = "dsh-copree-perch";
function injectStyles(tagId, css2) {
  if (typeof document === "undefined") return;
  const selector = "style[data-plugin-css=" + JSON.stringify(tagId) + "]";
  if (document.querySelector(selector) !== null) return;
  const tag = document.createElement("style");
  tag.dataset.plugin = PLUGIN_ID;
  tag.dataset.pluginCss = tagId;
  tag.textContent = css2;
  document.head.appendChild(tag);
}

// css-module:./panel.module.css
var css = "/* \u6816\u6728\u9762\u677F\u7684\u6837\u5F0F\u3002\n *\n * \u6784\u5EFA\u671F\u7531 scripts/css-modules.mjs \u5904\u7406\uFF1A\u7C7B\u540D\u52A0\u5185\u5BB9 hash\uFF08card \u2192 1a2b3c_card\uFF09\uFF0C\n * \u540C\u65F6\u751F\u6210 import styles from './panel.module.css' \u7684\u6620\u5C04\u5BF9\u8C61\uFF1B\u6CE8\u5165\u8D70\u5E73\u53F0\u7EA6\u5B9A\n * \uFF08<style data-plugin data-plugin-css>\uFF0C\u89C1 src/css-inject.ts\uFF09\u3002\n *\n * \u8272\u503C\u4ECE\u5E73\u53F0\u751F\u6210\uFF08\u89C1\u4E0B\u65B9 @import\uFF09\uFF1A\u9762\u677F\u8DD1\u5728 DSH \u7684\u9875\u9762\u91CC\uFF0C\u90A3\u91CC\u6CA1\u6709\u5E73\u53F0\u7684 --tw-*\n * \u8BED\u4E49\u8272\uFF0C\u8981\u300C\u8DDF\u5E73\u53F0 AI \u5361\u7247\u4E00\u6A21\u4E00\u6837\u300D\u53EA\u80FD\u628A\u503C\u642C\u8FC7\u6765\uFF1B\u642C\u7684\u52A8\u4F5C\u4EA4\u7ED9\u811A\u672C\uFF0C\u4E0D\u9760\u624B\u6284\u3002\n *\n * \u5361\u7247\u7167\u6284\u5E73\u53F0 .card + .card-tinted.tint-deep\uFF1A\n *   .tintLine  \u6D41\u5185 4px \u9876\u7EBF\uFF08\u628A\u5185\u5BB9\u538B\u4E0B 4px\uFF09\n *   .tintWash  \u7EDD\u5BF9\u5B9A\u4F4D\u3001\u4ECE 4px \u8D77\uFF0C\u76D6\u5728\u5185\u5BB9\u4E4B\u4E0A \u2014\u2014\u300C\u900F\u300D\u5C31\u662F\u8FD9\u4E48\u6765\u7684\n *   .cardRow   \u5DE6\u8EAB\u4EFD\u533A 172px + \u53F3\u4FE1\u606F\u533A\uFF1B\u5361\u5BBD \u2265648px \u624D\u6A2A\u6392\uFF08\u4E0E\u5E73\u53F0\u540C\u4E00\u65AD\u70B9\uFF09\n */\n\n/* \u8272\u677F\uFF1A`tokens.generated.css` \u7531 scripts/tokens.mjs \u4ECE\u5E73\u53F0 frontend/src/index.css \u7684\n * \u65E5\u95F4 :root \u6BB5\u751F\u6210\uFF0C\u4E0D\u8981\u624B\u6539\uFF1B\u6539\u5E73\u53F0\u914D\u8272\u540E\u8DD1\u4E00\u6B21\u6784\u5EFA\uFF0C\u751F\u6210\u7269\u4E0E\u63D2\u4EF6\u4E00\u8D77\u66F4\u65B0\u3002\n *\n * \u751F\u6210\u7269\u6302\u5728 :root \u800C\u4E0D\u662F .root\uFF1A\u6D6E\u5C42\u4E0E\u53F3\u680F\u7684\u5916\u58F3\uFF08sheet / pane\uFF09\u5728 .root **\u4E4B\u5916**\uFF0C\n * \u53D8\u91CF\u8DDF\u7740\u7EC4\u4EF6\u8D70\u4F1A\u8BA9\u5916\u58F3\u62FF\u4E0D\u5230\u503C \u2014\u2014 \u80CC\u666F\u3001\u8FB9\u6846\u3001\u5B57\u8272\u4F1A\u4E00\u8D77\u5931\u6548\uFF0C\u6D6E\u5C42\u53D8\u6210\u88F8\u6587\u5B57\u3002\n * \u53D8\u91CF\u540D\u5E26 --pp- \u524D\u7F00\uFF0C\u6CE8\u5165\u5230\u5BBF\u4E3B\u9875\u9762\u4E5F\u4E0D\u4F1A\u548C DSH \u81EA\u5DF1\u7684\u53D8\u91CF\u649E\u3002\n *\n * \u4E3A\u4EC0\u4E48\u662F\u751F\u6210\u4E0D\u662F\u624B\u6284\uFF1A\u63D2\u4EF6\u8DD1\u5728 DSH \u9875\u9762\u91CC\uFF0C\u90A3\u91CC\u6CA1\u6709\u5E73\u53F0\u7684 --tw-* \u8BED\u4E49\u8272\uFF0C\n * \u300C\u8DDF\u5E73\u53F0\u4E00\u6A21\u4E00\u6837\u300D\u53EA\u80FD\u628A\u503C\u642C\u8FC7\u6765\uFF1B\u624B\u6284\u7684\u6F02\u79FB\u6CA1\u4EBA\u53D1\u73B0\uFF0C\u751F\u6210\u7269\u8FDB git diff \u5C31\u770B\u5F97\u5230\u3002 */\n/* SPDX-License-Identifier: MIT */\n/* \u7531 scripts/tokens.mjs \u751F\u6210 \u2014\u2014 \u4E0D\u8981\u624B\u6539\u3002 */\n/* \u6765\u6E90\uFF1Afrontend/src/index.css \u7684\u65E5\u95F4 :root \u6BB5\uFF1B\u6539\u5E73\u53F0\u914D\u8272\u540E\u91CD\u8DD1\u6784\u5EFA\u5373\u540C\u6B65\u3002 */\n:root {\n  --pp-surface: 255 255 255;\n  --pp-elevated: 243 243 245;\n  --pp-canvas: 248 250 252;\n  --pp-border: 203 213 225;\n  --pp-text: 17 24 39;\n  --pp-text-secondary: 75 85 99;\n  --pp-text-muted: 107 114 128;\n  --pp-primary-50: 245 243 255;\n  --pp-primary-400: 109 40 217;\n  --pp-primary-500: 139 92 246;\n  --pp-primary-600: 109 40 217;\n  --pp-accent-400: 251 191 36;\n  --pp-accent-500: 180 83 9;\n  --pp-mint-400: 16 185 129;\n  --pp-mint-500: 52 211 153;\n  --pp-mint-600: 4 120 87;\n  --pp-rose-400: 201 54 79;\n  --pp-rose-500: 232 74 105;\n  --pp-r-card: 1rem;\n}\n\n\n/* \u672C\u63D2\u4EF6\u81EA\u5DF1\u7684\u5143\u7D20\u9ED8\u8BA4 border-box\u3002\u5BBF\u4E3B\u9875\u9762\u4E0D\u4E00\u5B9A\u6709 Tailwind \u7684 preflight\uFF0C\n   \u5728 content-box \u4E0B width:100% \u7684\u8F93\u5165\u6846\u518D\u52A0 24px \u5185\u8DDD\u4E0E 2px \u63CF\u8FB9\uFF0C\u4F1A\u9876\u51FA\u9762\u677F\u53F3\u8FB9\u754C\n   \uFF08\u771F\u673A\u4E0A\u8F93\u5165\u6846\u4F38\u51FA\u5361\u7247\uFF0C\u88AB\u6D6E\u5C42\u88C1\u6389\uFF09\u3002\u53EA\u5708\u6211\u4EEC\u81EA\u5DF1\u4E09\u5904\u5916\u58F3\uFF0C\u4E0D\u78B0\u5BBF\u4E3B\u3002 */\n.pp657f21_root, .pp657f21_root *, .pp657f21_sheet, .pp657f21_sheet *, .pp657f21_pane, .pp657f21_pane * { box-sizing: border-box; }\n\n.pp657f21_root {\n  font-size: 13px;\n  line-height: 1.55;\n  color: rgb(var(--pp-text));\n}\n\n.pp657f21_head { display: flex; align-items: center; gap: 10px; margin-bottom: 12px; }\n.pp657f21_title { font-size: 16px; font-weight: 650; letter-spacing: .01em; }\n.pp657f21_sub { font-size: 12px; color: rgb(var(--pp-text-muted)); }\n.pp657f21_spacer { flex: 1; }\n\n/* \u6309\u94AE\uFF1A\u7167\u5E73\u53F0 .btn / .btn-primary / .btn-secondary \u7684\u89C4\u8303\u503C\u6284 \u2014\u2014\n   \u56FA\u5B9A 32px \u9AD8\uFF08\u5361\u5185\u4E00\u5207\u6309\u94AE\u90FD\u662F\u8FD9\u4E00\u6863\uFF09\u3001\u80F6\u56CA\u5706\u89D2 = \u9AD8\u5EA6\u7684\u4E00\u534A\u300112px \u5B57\u3001500 \u5B57\u91CD\u3002\n   \u4EE5\u524D\u662F 6px \u5185\u8DDD + 8px \u5706\u89D2\uFF0C\u8DDF\u5E73\u53F0\u7684 32px \u80F6\u56CA\u6446\u5728\u540C\u4E00\u5F20\u5361\u91CC\uFF0C\u300C\u4E00\u4E2A\u5706\u4E00\u4E2A\u65B9\u300D\u3002 */\n.pp657f21_btn {\n  display: inline-flex; align-items: center; justify-content: center; gap: 4px;\n  height: 32px; padding: 0 14px; border-radius: 16px;\n  appearance: none; cursor: pointer; font: inherit; font-size: 12px; font-weight: 500;\n  white-space: nowrap;\n  border: 1px solid rgb(var(--pp-border));\n  background: rgb(var(--pp-surface)); color: rgb(var(--pp-text-secondary));\n  box-shadow: 0 1px 2px rgb(0 0 0 / .05);\n  transition: background-color .15s ease, color .15s ease, border-color .15s ease;\n}\n.pp657f21_btn:hover:not(:disabled) { background: rgb(var(--pp-elevated)); color: rgb(var(--pp-text)); }\n.pp657f21_btn:disabled { opacity: .5; cursor: not-allowed; }\n.pp657f21_btn:focus-visible { outline: 2px solid rgb(var(--pp-primary-400) / .5); outline-offset: 1px; }\n\n/**\n * \u4FA7\u8FB9\u680F\u6536\u8D77\uFF08rail\uFF09\u65F6\u7528\u7684\u65B9\u94AE\uFF1A\u53EA\u653E\u5F97\u4E0B\u4E00\u4E2A\u56FE\u6807\u3002\n * \u6536\u8D77\u540E\u7684 footer action \u662F 36px \u7684\u69FD\u4F4D\uFF0C\u5E26\u5185\u8FB9\u8DDD\u7684\u6587\u5B57\u6309\u94AE\u4F1A\u88AB\u6324\u5230\u6EA2\u51FA\n * \uFF08\u300C\u6816\u6728\u300D\u4E24\u5B57\u5728 rail \u91CC\u6362\u884C\u6210\u65B9\u5757\uFF0C\u5B9E\u6D4B\u8FC7\uFF09\uFF0C\u6240\u4EE5 rail \u53EA\u7559\u56FE\u6807\u3002\n */\n.pp657f21_footerRail {\n  display: inline-flex; align-items: center; justify-content: center;\n  width: 32px; height: 32px; padding: 0;\n  border-radius: 16px; appearance: none; cursor: pointer;\n  border: 1px solid rgb(var(--pp-border));\n  background: rgb(var(--pp-surface)); color: rgb(var(--pp-text-secondary));\n  transition: background-color .15s ease, color .15s ease, border-color .15s ease;\n}\n.pp657f21_footerRail:hover { background: rgb(var(--pp-elevated)); color: rgb(var(--pp-text)); }\n.pp657f21_footerRail:focus-visible { outline: 2px solid rgb(var(--pp-primary-400) / .5); outline-offset: 1px; }\n.pp657f21_btnPrimary {\n  border-color: transparent; background: rgb(var(--pp-primary-500)); color: #fff;\n  box-shadow: none;\n}\n.pp657f21_btnPrimary:hover:not(:disabled) { background: rgb(var(--pp-primary-600)); color: #fff; }\n.pp657f21_btnDanger {\n  border-color: rgb(var(--pp-rose-500) / .45); color: rgb(var(--pp-rose-500));\n}\n.pp657f21_btnDanger:hover:not(:disabled) {\n  background: rgb(var(--pp-rose-500) / .1); color: rgb(var(--pp-rose-500));\n}\n\n/* \u9AD8\u7EA7\u5361\uFF1A\u4E0E\u5E73\u53F0 TintedCard(deep) \u540C\u6784\u3002\u9876\u7EBF 4px + \u7EBF\u4E0B\u65B9\u540C\u4E00\u6761\u6E10\u53D8\u94FA\u6EE1\u5361\u9762\n   \uFF08wash \u76D6\u5728\u5185\u5BB9\u4E4B\u4E0A\uFF0C\u7EBF\u4E0D\u4F1A\u88AB\u53E0\u6DF1\uFF09\u3002\u6E10\u53D8\u53D6 .card-tinted.tint-deep \u539F\u503C\u3002 */\n.pp657f21_cardWrap { margin-bottom: 12px; }\n.pp657f21_card {\n  position: relative; overflow: hidden;\n  border: 1px solid rgb(var(--pp-border));\n  border-radius: var(--pp-r-card);\n  background-color: rgb(var(--pp-surface));\n  color: rgb(var(--pp-text));\n  box-shadow: 0 10px 30px -16px rgb(0 0 0 / .3);\n  --pp-tint: rgb(var(--pp-primary-500) / .5), rgb(var(--pp-accent-400) / .3), rgb(var(--pp-primary-500) / .1);\n}\n.pp657f21_tintLine { height: 4px; background-image: linear-gradient(to right, var(--pp-tint)); }\n.pp657f21_tintWash {\n  position: absolute; inset: 4px 0 0 0; pointer-events: none;\n  background-image: linear-gradient(to right, var(--pp-tint));\n}\n/* \u4E24\u680F\u8FD8\u662F\u7AD6\u6392\u7531 JS \u5B9E\u6D4B\u5361\u5BBD\u51B3\u5B9A\uFF08\u4E0E\u5E73\u53F0 AI \u8BE6\u60C5\u9875\u540C\u4E00\u4E2A\u65AD\u70B9 648\u3001\u540C\u4E00\u6761\u5224\u636E\uFF1A\n   \u91CF\u5361\u7247\u81EA\u5DF1\u800C\u4E0D\u662F\u89C6\u53E3\uFF09\u3002\u4E0D\u7528 container query \u2014\u2014 \u5B83\u5728\u6D6E\u5C42\u91CC\u4F1A\u53CD\u590D\u89E6\u53D1\u5E03\u5C40\u6D4B\u91CF\u3002 */\n.pp657f21_cardRow { display: flex; flex-direction: column; }\n.pp657f21_row { flex-direction: row; align-items: stretch; }\n\n.pp657f21_identity {\n  /* \u5173\u952E\uFF1A\u4E0E\u5E73\u53F0\u4E00\u81F4\uFF0C\u8EAB\u4EFD\u533A\u662F\u5B9A\u4F4D\u5143\u7D20\uFF08\u5E73\u53F0\u7684 class \u91CC\u6709 relative\uFF09\u3002\n     wash \u662F\u7EDD\u5BF9\u5B9A\u4F4D\u3001DOM \u91CC\u6392\u5728 cardRow \u4E4B\u524D\uFF1B\u8EAB\u4EFD\u533A\u4E00\u65E6\u5B9A\u4F4D\uFF0C\u5C31\u7ED8\u5236\u5728 wash \u4E4B\u4E0A\uFF0C\n     \u5361\u9762\u56E0\u6B64\u53EA\u5269\u300C\u9876\u7EBF + \u533A\u5757\u4E4B\u95F4\u7684\u8FB9\u6846\u7F1D\u9699\u300D\u900F\u51FA\u7684\u90A3\u70B9\u6E10\u53D8 \u2014\u2014 \u800C\u4E0D\u662F\u6574\u5757\u88AB wash \u67D3\u8272\u3002\n     \u4E4B\u524D\u6F0F\u4E86\u8FD9\u6761\uFF0C\u7AD6\u5C4F\u6574\u5F20\u5361\u90FD\u5E26\u5DE6\u53F3\u6E10\u53D8\u3002 */\n  position: relative;\n  display: flex; flex-direction: column; align-items: center; justify-content: center;\n  /* \u5E73\u53F0 stacked \u5206\u652F\uFF1Apx-5 pt-6 pb-5 */\n  padding: 24px 20px 20px;\n  border-bottom: 1px solid rgb(var(--pp-primary-500) / .2);\n  /* \u7AD6\u6392\uFF1A\u4E0A\u900F\u660E\u3001\u4E0B\u6DE1\u7D2B\uFF08\u5E73\u53F0 stacked \u5206\u652F\u539F\u503C\uFF09 */\n  background-image: linear-gradient(to bottom, transparent, rgb(var(--pp-primary-50) / .8));\n}\n.pp657f21_row .pp657f21_identity {\n  width: 172px; flex: none; padding: 24px 16px;\n  border-bottom: 0; border-right: 1px solid rgb(var(--pp-primary-500) / .2);\n}\n.pp657f21_main {\n  position: relative; min-width: 0; flex: 1;\n  /* \u5E73\u53F0 stacked \u5206\u652F\uFF1Apx-5 pt-4 pb-5 */\n  padding: 16px 20px 20px;\n  background-image: linear-gradient(to bottom, rgb(var(--pp-primary-50) / .8), rgb(var(--pp-primary-50) / .28));\n}\n.pp657f21_row .pp657f21_main {\n  padding: 20px;\n  /* \u6A2A\u6392\uFF1A\u6700\u53F3\u7AEF\u4E0D\u94FA\uFF0C\u9732\u51FA wash \u7684\u6536\u5C3E\uFF08\u5E73\u53F0\u975E stacked \u5206\u652F\u539F\u503C\uFF09 */\n  background-image: linear-gradient(to left, transparent, rgb(var(--pp-primary-50) / .8));\n}\n\n.pp657f21_avatar {\n  width: clamp(112px, 34vw, 176px); height: clamp(112px, 34vw, 176px);\n  flex: none; overflow: hidden; display: grid; place-items: center;\n  padding: 0; border: 0;\n  /* \u4E0E\u4E3B\u7AD9 AI \u8BE6\u60C5\u5361\u540C\u4E00\u4E2A\u5706\u89D2\uFF1Arounded-3xl = 24px\u3002 */\n  border-radius: 24px;\n  background: rgb(var(--pp-primary-500) / .1);\n  box-shadow: 0 0 0 2px rgb(var(--pp-primary-500) / .2);\n  color: rgb(var(--pp-primary-400));\n  font-size: 32px; font-weight: 600;\n  /* \u5E73\u53F0\uFF1Atransition-transform hover:scale-[1.02] */\n  transition: transform .12s ease;\n}\n.pp657f21_avatar:hover { transform: scale(1.02); }\n.pp657f21_row .pp657f21_avatar { width: clamp(96px, 12vw, 128px); height: clamp(96px, 12vw, 128px); }\n/* \u5934\u50CF\u56FE\u53E0\u5728\u673A\u5668\u4EBA\u56FE\u6807\u4E4B\u4E0A\uFF1A\u52A0\u8F7D\u5B8C\u6210\u524D\u900F\u660E\uFF08\u5426\u5219\u7F13\u5B58\u91CC\u5931\u6548\u7684\u5934\u50CF\u5730\u5740\u4F1A\u5148\u9732\u4E00\u77AC\n   \u6D4F\u89C8\u5668\u7684\u300C\u788E\u56FE\u300D\u56FE\u6807\uFF09\uFF0C\u52A0\u8F7D\u6210\u529F\u624D\u6D6E\u4E0A\u6765\u3002\u5BB9\u5668\u56E0\u6B64\u8981\u5B9A\u4F4D\u3002 */\n.pp657f21_avatar, .pp657f21_itemAvatar { position: relative; }\n.pp657f21_avatarImg {\n  position: absolute; inset: 0;\n  width: 100%; height: 100%; object-fit: cover; display: block;\n}\n.pp657f21_avatarImgPending { opacity: 0; }\n\n/* \u5361\u7247\u5E95\u6BB5\uFF08\u843D\u70B9\u63A7\u4EF6 + \u5E27\uFF09\uFF1A\u8DE8\u4E24\u680F\uFF0C\u5E95\u8272\u53D6\u5E73\u53F0\u300C\u7CFB\u7EDF\u63D0\u793A\u8BCD\u300D\u533A\u90A3\u4E00\u6761 \u2014\u2014\n   \u6A2A\u6392\u65F6\u4ECE\u5DE6\u4FA7 172px \u6EE1\u6D53\u5EA6\u5411\u53F3\u6DE1\u51FA\uFF0C\u4E0E\u8EAB\u4EFD\u533A\u7684\u7AD6\u76F4\u6E10\u53D8\u5728\u4EA4\u754C\u5904\u63A5\u4E0A\u3002 */\n.pp657f21_prompt {\n  position: relative;\n  /* \u5E73\u53F0\uFF1Apx-5 py-4 */\n  padding: 16px 20px;\n  background-image: linear-gradient(to bottom, rgb(var(--pp-primary-50) / .28), transparent);\n}\n.pp657f21_row .pp657f21_prompt {\n  background-image: linear-gradient(to right,\n    rgb(var(--pp-primary-50) / .8) 0,\n    rgb(var(--pp-primary-50) / .8) 172px,\n    transparent 100%);\n}\n\n\n/* \u5934\u50CF\u6309\u94AE\uFF1A\u8BE6\u60C5\u9875\u70B9\u5934\u50CF\u5C31\u6362\uFF08\u4E0E\u4E3B\u7AD9\u4E00\u81F4\uFF09\u3002\u60AC\u505C\u65F6\u538B\u4E00\u5C42\u300C\u66F4\u6362\u300D\u63D0\u793A\uFF0C\n   \u4E0D\u70B9\u4E5F\u80FD\u770B\u51FA\u8FD9\u91CC\u53EF\u70B9\u3002 */\n.pp657f21_avatarButton {\n  position: relative; display: block; width: fit-content;\n  padding: 0; border: 0; background: none;\n  /* \u4E0E\u5934\u50CF\u540C\u5706\u89D2\uFF1A\u9AD8\u4EAE\u5C42\u5F62\u72B6\u5FC5\u987B\u8DDF\u5934\u50CF\u4E00\u81F4\uFF0C\u5426\u5219 hover \u65F6\u50CF\u8D34\u4E86\u4E00\u5757\u65B9\u7070\u677F */\n  border-radius: 24px; cursor: pointer; line-height: 0;\n}\n.pp657f21_avatarHint {\n  position: absolute; inset: 0; display: grid; place-items: center;\n  border-radius: 24px; background: rgb(17 24 39 / .38); color: #fff;\n  font-size: 13px; font-weight: 500; line-height: 1;\n  opacity: 0; transition: opacity .15s ease;\n}\n.pp657f21_avatarButton:hover .pp657f21_avatarHint, .pp657f21_avatarButton:focus-visible .pp657f21_avatarHint { opacity: 1; }\n.pp657f21_avatarPreview { display: grid; place-items: center; margin-top: 10px; }\n/* \u6302\u724C\u5FBD\u7AE0\uFF1A\u4E0E\u5E73\u53F0\u89D2\u8272\u5361\u540C\u4E00\u4E2A\u505A\u6CD5 \u2014\u2014\n *   \u5916\u5C42 .badgeWrap \u53EA\u8D1F\u8D23\u88C1\uFF08overflow: hidden\uFF09\uFF0C\n *   \u5185\u5C42 .badge \u7528 margin-top: -8px \u628A\u81EA\u5DF1\u9876\u51FA\u5BB9\u5668 8px\uFF0C\n * \u4E8E\u662F\u5FBD\u7AE0\u4E0A\u6CBF\u88AB\u5207\u5E73\u3001\u538B\u4F4F\u5934\u50CF\u4E0B\u6CBF\uFF0C\u53EA\u9732\u4E0B\u534A\u4E2A\uFF08\u4E0A\u76F4\u4E0B\u5706\u7684\u6302\u724C\uFF09\u3002\n * \u6CE8\u610F -8px \u5FC5\u987B\u52A0\u5728\u5185\u5C42\uFF1A\u52A0\u5728\u5916\u5C42\u7B49\u4E8E\u6574\u5757\u4E0A\u79FB\uFF0C\u4EC0\u4E48\u4E5F\u88C1\u4E0D\u5230\u3002 */\n.pp657f21_badgeWrap {\n  position: relative; display: flex; justify-content: center;\n  overflow: hidden; flex: none;\n}\n.pp657f21_badge {\n  display: inline-block; margin-top: -8px;\n  font-size: 12px; line-height: 1.4; white-space: nowrap;\n  padding: 6px 10px 2px; border-radius: 0 0 12px 12px;\n  border: 1px solid transparent;\n}\n.pp657f21_badgeMint { background: rgb(var(--pp-mint-400) / .15); color: rgb(var(--pp-mint-400)); border-color: rgb(var(--pp-mint-400) / .3); }\n.pp657f21_badgeRose { background: rgb(var(--pp-rose-400) / .15); color: rgb(var(--pp-rose-400)); border-color: rgb(var(--pp-rose-400) / .3); }\n.pp657f21_badgeAccent { background: rgb(var(--pp-accent-400) / .15); color: rgb(var(--pp-accent-400)); border-color: rgb(var(--pp-accent-400) / .3); }\n.pp657f21_badgeMuted { background: rgb(var(--pp-elevated)); color: rgb(var(--pp-text-secondary)); border-color: rgb(var(--pp-border) / .3); }\n\n/* \u5E73\u53F0\uFF1Amt-1 + px-1 + break-keep + text-lg font-semibold + [overflow-wrap:anywhere]\n   \u2014\u2014 keep-all \u8BA9\u4E2D\u6587\u4E0D\u9010\u5B57\u4E71\u65AD\uFF0Canywhere \u53EA\u515C\u5E95\u300C\u4E00\u4E2A\u8BCD\u6BD4\u8FD9\u4E00\u680F\u8FD8\u5BBD\u300D */\n.pp657f21_name {\n  margin-top: 4px; padding: 0 4px;\n  font-size: 18px; font-weight: 600; line-height: 1.35;\n  text-align: center; word-break: keep-all; overflow-wrap: anywhere;\n}\n.pp657f21_status {\n  margin-top: 6px; font-size: 12px; font-weight: 500; text-align: center;\n  color: rgb(var(--pp-primary-400));\n  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;\n}\n/* \u300C\u6807\u8BC6\uFF1A\u300D\u662F\u8BF4\u660E\u8BCD\uFF0C\u4E0D\u662F\u952E\u540D\u7684\u4E00\u90E8\u5206\uFF1A\u7528\u6B63\u6587\u5B57\u4F53\u3001\u6B21\u7EA7\u8272\uFF0C\u522B\u8DDF\u7740\u7B49\u5BBD\u7D2B\u5B57 */\n.pp657f21_statusHint {\n  color: rgb(var(--pp-text-muted));\n  font-family: inherit; font-weight: 400;\n}\n\n/* \u53F3\u533A\u4E09\u683C\u6307\u6807\uFF1A\u6D45\u5E95 + \u6807\u7B7E\u5728\u4E0A\u3001\u6570\u503C\u5728\u4E0B\uFF08\u5E73\u53F0 CardStat \u7684\u59FF\u6001\uFF09 */\n.pp657f21_stats { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; }\n.pp657f21_stat { border-radius: 12px; padding: 10px 12px; }\n.pp657f21_statPrimary { background: rgb(var(--pp-primary-500) / .06); color: rgb(var(--pp-primary-500)); }\n.pp657f21_statMint { background: rgb(var(--pp-mint-500) / .06); color: rgb(var(--pp-mint-600)); }\n.pp657f21_statAccent { background: rgb(var(--pp-accent-500) / .06); color: rgb(var(--pp-accent-500)); }\n.pp657f21_statHead { display: flex; align-items: center; gap: 6px; font-size: 10px; line-height: 14px; }\n.pp657f21_statValue {\n  margin-top: 4px; font-size: 16px; font-weight: 600;\n  font-variant-numeric: tabular-nums; color: rgb(var(--pp-text));\n}\n\n.pp657f21_section { margin-top: 16px; } /* \u5E73\u53F0 mt-4 */\n.pp657f21_label {\n  font-size: 10px; line-height: 14px; font-weight: 500;\n  text-transform: uppercase; letter-spacing: .06em;\n  color: rgb(var(--pp-text-muted));\n}\n/* \u5C0F\u6807\u7B7E\u4E0B\u9762\u7684\u6B63\u6587\uFF08\u5E73\u53F0\u300C\u7B80\u4ECB\u300D\u4F4D\uFF1Atext-sm + text-secondary + leading-relaxed\uFF09 */\n/* \u5E73\u53F0\uFF1Amt-1.5 text-sm text-textSecondary leading-relaxed line-clamp-4 */\n.pp657f21_body {\n  margin-top: 6px; font-size: 14px; line-height: 1.625;\n  color: rgb(var(--pp-text-secondary)); overflow-wrap: anywhere;\n  display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 4;\n  overflow: hidden;\n}\n/* \u6700\u4E0B\u9762\u90A3\u884C\u5C0F\u5B57\uFF08\u5E73\u53F0\u300C\u521B\u5EFA\u4E8E \u2026\u300D\u4F4D\uFF1Atext-3xs = 10px + muted\uFF09 */\n.pp657f21_meta {\n  margin-top: 12px; font-size: 10px; line-height: 14px;\n  color: rgb(var(--pp-text-muted)); font-variant-numeric: tabular-nums;\n}\n/* \u5E27\u8868\uFF1A\u72B6\u6001\u70B9 + \u5E27\u540D + \u4F1A\u8BDD id + \u72B6\u6001\u3002\u4F1A\u8BDD id \u53EF\u622A\u65AD\uFF0C\u5176\u4F59\u4E0D\u6362\u884C \u2014\u2014\n   \u4E00\u884C\u8BFB\u6210\u300C\u54EA\u4E00\u5904 \u2192 \u54EA\u6761\u4F1A\u8BDD \u2192 \u73B0\u5728\u4EC0\u4E48\u72B6\u6001\u300D\uFF0C\u987A\u5E8F\u4E0E\u5BBF\u4E3B\u4FA7\u843D\u70B9\u8868\u4E00\u81F4\u3002 */\n.pp657f21_frames {\n  display: flex; flex-direction: column; gap: 6px; margin-top: 8px;\n  /* \u7FA4\u591A\u7684 AI \u5E27\u8868\u53EF\u80FD\u5341\u51E0\u884C\uFF1A\u9650\u9AD8\u6EDA\u52A8\uFF0C\u9762\u677F\u4E0D\u81F3\u4E8E\u88AB\u4E00\u5F20\u8868\u6491\u5230\u5929\u4E0A\u53BB */\n  max-height: 176px; overflow: auto;\n}\n.pp657f21_frame { display: flex; align-items: center; gap: 8px; font-size: 12px; color: rgb(var(--pp-text-secondary)); }\n.pp657f21_frameName { flex: none; }\n.pp657f21_frameSession {\n  flex: 1; min-width: 0;\n  font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 11px;\n  color: rgb(var(--pp-text-muted));\n  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;\n}\n.pp657f21_frameStatus { flex: none; font-size: 11px; }\n.pp657f21_dot { width: 7px; height: 7px; border-radius: 50%; flex: none; }\n.pp657f21_dotOn { background: rgb(var(--pp-mint-400)); box-shadow: 0 0 0 3px rgb(var(--pp-mint-400) / .16); }\n.pp657f21_dotErr { background: rgb(var(--pp-rose-500)); box-shadow: 0 0 0 3px rgb(var(--pp-rose-500) / .16); }\n.pp657f21_chips { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 6px; }\n.pp657f21_chip {\n  display: inline-block; font-size: 10px; line-height: 14px; padding: 1px 6px;\n  border-radius: 999px; background: rgb(0 0 0 / .05); color: rgb(var(--pp-text-secondary));\n  max-width: 150px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;\n}\n\n/* \u2500\u2500 \u8BBE\u7F6E\u533A\uFF1A\u5E73\u53F0\u8BBE\u7F6E\u9875\u7684\u300C\u5206\u6BB5\u5361 + 32px \u80F6\u56CA\u63A7\u4EF6\u300D\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\n   \u5361\u5E95\u662F wash \u900F\u51FA\u6765\u7684\u6DE1\u6E10\u53D8\u3002\u5E73\u53F0\u90A3\u5F20\u5361\u7684\u5E95\u6BB5\u653E\u7684\u662F\u7EAF\u6587\u672C\uFF08\u7CFB\u7EDF\u63D0\u793A\u8BCD\uFF09\uFF0C\u63A7\u4EF6\n   \u76F4\u63A5\u6F02\u5728\u6E10\u53D8\u4E0A\u4F1A\u53D1\u810F\uFF08\u767D\u8272\u80F6\u56CA\u5E95\u4E0B\u900F\u51FA\u7D2B\u9EC4\uFF09\uFF0C\u6240\u4EE5\u63A7\u4EF6\u6536\u8FDB\u4E00\u5757\u5B9E\u5E95\u6D45\u9762\u677F\uFF1A\n   \u6E10\u53D8\u53EA\u5728\u9762\u677F\u5916\u7F18\u4E0E\u533A\u5757\u7F1D\u9699\u900F\u51FA\u6765\uFF0C\u63A7\u4EF6\u81EA\u8EAB\u7528\u5E73\u53F0 canvas \u5E95 + 32px \u80F6\u56CA\u3002 */\n.pp657f21_panel {\n  margin-top: 12px; padding: 12px 14px;\n  border-radius: 14px;\n  background: rgb(var(--pp-surface));\n  border: 1px solid rgb(var(--pp-border) / .55);\n}\n.pp657f21_hint { margin: 4px 0 0; font-size: 11px; line-height: 16px; color: rgb(var(--pp-text-muted)); }\n.pp657f21_panelLead { margin-top: 0; }\n\n/* \u5206\u6BB5\u5361\uFF1A\u5E73\u53F0 SettingsPage \u7684\u300C\u6574\u5361\u53EF\u9009\u300D\u5F62\u6001 \u2014\u2014\n   \u9009\u4E2D border-primary-500 + bg-primary-500/10 + text-primary-400\uFF0C\n   \u672A\u9009 border / canvas \u5E95 / text-secondary\uFF0Chover \u53EA\u4EAE\u8FB9\u6846\u3002\n   \u6807\u9898 14px/500\uFF1B\u8BF4\u660E 10px\uFF08\u5E73\u53F0 text-3xs\uFF09\u300170% \u900F\u660E\u3002\n   \u9762\u677F\u5BBD\u5EA6\u4E0D\u56FA\u5B9A\uFF08\u6D6E\u5C42 / \u53F3\u680F / \u8BBE\u7F6E\u9875\u4E09\u5904\uFF09\uFF0C\u7528 flex-wrap \u800C\u4E0D\u662F\u65AD\u70B9\u3002 */\n.pp657f21_opts { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 8px; }\n.pp657f21_opt {\n  flex: 1 1 180px; display: flex; flex-direction: column; align-items: flex-start;\n  appearance: none; cursor: pointer; text-align: left;\n  padding: 12px 16px; border-radius: 16px;\n  border: 1px solid rgb(var(--pp-border));\n  background: rgb(var(--pp-canvas)); color: rgb(var(--pp-text-secondary));\n  font: inherit;\n  transition: border-color .15s ease, background .15s ease, color .15s ease;\n}\n.pp657f21_opt:hover:not(:disabled) { border-color: rgb(var(--pp-primary-500) / .3); }\n.pp657f21_optOn {\n  border-color: rgb(var(--pp-primary-500));\n  background: rgb(var(--pp-primary-500) / .1);\n  color: rgb(var(--pp-primary-400));\n}\n.pp657f21_optTitle { font-size: 14px; font-weight: 500; line-height: 1.35; }\n.pp657f21_optDesc { margin-top: 2px; font-size: 10px; line-height: 14px; font-weight: 400; opacity: .7; }\n/* \u300C\u751F\u6548\u4E2D\u300D\u5C0F\u724C\uFF1A\u4E0E\u5E73\u53F0 badge \u540C\u4E00\u6863\uFF0810px \u80F6\u56CA\u3001\u6D45\u7EFF\u5E95\u6DF1\u7EFF\u5B57\uFF09\u3002\n   \u53EA\u6302\u5728\u5F53\u524D\u751F\u6548\u7684\u90A3\u5F20\u5206\u6BB5\u5361\u4E0A\u2014\u2014\u300C\u54EA\u4E00\u6761\u6B63\u5728\u751F\u6548\u300D\u4E0D\u7528\u518D\u731C\u3002 */\n.pp657f21_optTag {\n  margin-top: 6px; padding: 0 6px; border-radius: 999px;\n  font-size: 10px; line-height: 14px; font-weight: 500;\n  background: rgb(var(--pp-mint-400) / .15); color: rgb(var(--pp-mint-600));\n}\n\n/* \u5B50\u9009\u9879\uFF08\u53EA\u5728\u300C\u6240\u6709\u5E27\u5171\u7528\u4E00\u4E2A\u4F1A\u8BDD\u300D\u4E0B\u5C55\u5F00\uFF09\uFF1A\u5DE6\u8FB9\u4E00\u9053\u7EC6\u7AD6\u7EBF\u8868\u793A\u4ECE\u5C5E\uFF0C\n   \u4E0D\u7528\u7F29\u8FDB\u2014\u2014\u5206\u6BB5\u5361\u8981\u5360\u6EE1\u5BBD\u5EA6\uFF0C\u7F29\u8FDB\u4F1A\u628A\u5B83\u538B\u7A84\u4E00\u884C\u5B57\u3002 */\n.pp657f21_subBlock {\n  margin-top: 10px; padding: 4px 0 0 12px;\n  border-left: 2px solid rgb(var(--pp-primary-500) / .2);\n}\n.pp657f21_fieldRow { display: block; margin-top: 10px; }\n.pp657f21_fieldLabel {\n  display: block; margin-bottom: 6px;\n  font-size: 12px; font-weight: 500; color: rgb(var(--pp-text-secondary));\n}\n/* \u5355\u884C\u8F93\u5165\uFF1A\u5E73\u53F0 .field\uFF0832px \u80F6\u56CA\u3001canvas \u5E95\u3001\u805A\u7126 3px \u4E3B\u8272\u73AF\uFF09 */\n.pp657f21_field {\n  width: 100%; height: 32px; padding: 0 12px;\n  border: 1px solid rgb(var(--pp-border)); border-radius: 16px;\n  background: rgb(var(--pp-canvas)); color: rgb(var(--pp-text));\n  font: inherit; font-size: 14px;\n  transition: border-color .15s ease, box-shadow .15s ease;\n}\n.pp657f21_field::placeholder { color: rgb(var(--pp-text-muted)); }\n.pp657f21_field:focus {\n  outline: none;\n  border-color: rgb(var(--pp-primary-500));\n  box-shadow: 0 0 0 3px rgb(var(--pp-primary-500) / .25);\n}\n/* \u4F1A\u8BDD\u9009\u62E9\uFF1A\u641C\u7D22\u6846 + \u53EF\u70B9\u5217\u8868\u3002\u884C\u5185\u7B2C\u4E00\u884C\u6807\u9898\u4E0E\u65F6\u95F4\u3001\u7B2C\u4E8C\u884C\u4F1A\u8BDD id\uFF1B\n   \u9009\u4E2D\u6001\u6CBF\u7528\u5E73\u53F0\u300C\u6574\u5361\u53EF\u9009\u300D\u90A3\u5957\uFF08\u4E3B\u8272\u63CF\u8FB9 + 10% \u4E3B\u8272\u5E95 + \u4E3B\u8272\u6807\u9898\uFF09\u3002 */\n.pp657f21_search { margin-top: 10px; }\n.pp657f21_pickList {\n  display: flex; flex-direction: column; gap: 6px;\n  margin-top: 8px; max-height: 208px; overflow: auto;\n}\n.pp657f21_pick {\n  display: flex; flex-direction: column; gap: 2px; width: 100%;\n  padding: 8px 12px; border-radius: 12px; text-align: left;\n  border: 1px solid rgb(var(--pp-border));\n  background: rgb(var(--pp-surface)); color: rgb(var(--pp-text-secondary));\n  font: inherit; cursor: pointer;\n  transition: border-color .15s ease, background .15s ease;\n}\n.pp657f21_pick:hover { border-color: rgb(var(--pp-primary-500) / .35); }\n.pp657f21_pickOn { border-color: rgb(var(--pp-primary-500)); background: rgb(var(--pp-primary-500) / .1); }\n.pp657f21_pickHead { display: flex; align-items: baseline; gap: 8px; min-width: 0; }\n.pp657f21_pickTitle {\n  flex: 1; min-width: 0;\n  font-size: 13px; font-weight: 500; color: rgb(var(--pp-text));\n  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;\n}\n.pp657f21_pickOn .pp657f21_pickTitle { color: rgb(var(--pp-primary-400)); }\n.pp657f21_pickTime { flex: none; font-size: 10px; line-height: 14px; color: rgb(var(--pp-text-muted)); }\n.pp657f21_pickId {\n  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;\n  font-size: 10px; line-height: 14px; color: rgb(var(--pp-text-muted));\n  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;\n}\n\n.pp657f21_actions { display: flex; align-items: center; gap: 10px; margin-top: 12px; }\n.pp657f21_actions .pp657f21_err { margin: 0; }\n.pp657f21_note { font-size: 11px; color: rgb(var(--pp-text-muted)); }\n.pp657f21_err { font-size: 12px; color: rgb(var(--pp-rose-500)); margin-bottom: 10px; }\n.pp657f21_empty {\n  border: 1px dashed rgb(var(--pp-border)); border-radius: var(--pp-r-card);\n  padding: 22px 16px; text-align: center; font-size: 13px; color: rgb(var(--pp-text-muted));\n}\n.pp657f21_divider { height: 1px; background: rgb(var(--pp-border) / .6); margin: 16px 0 12px; }\n\n/* \u5165\u53E3\u65B9\u5F0F\uFF08\u8BBE\u7F6E\u9875\u5206\u533A\uFF09\uFF1A\u4E0E\u8BBE\u7F6E\u533A\u5206\u6BB5\u5361\u540C\u4E00\u5957\u503C\uFF0C\u53EA\u662F\u5DE6\u8FB9\u591A\u4E00\u9897\u5355\u9009\u70B9\u3002\n   \u4E24\u5904\u4E0D\u518D\u5404\u5199\u4E00\u5957\u300C\u9009\u4E2D\u6001\u300D\u2014\u2014\u540C\u4E00\u79CD\u4EA4\u4E92\uFF0C\u53EA\u8BE5\u6709\u4E00\u79CD\u957F\u76F8\u3002 */\n.pp657f21_entry { display: grid; gap: 10px; margin: 4px 0 10px; }\n.pp657f21_choice {\n  display: flex; gap: 10px; align-items: flex-start; cursor: pointer;\n  padding: 12px 16px; border-radius: 16px;\n  border: 1px solid rgb(var(--pp-border)); background: rgb(var(--pp-canvas));\n  transition: border-color .15s ease, background .15s ease;\n}\n.pp657f21_choiceOn { border-color: rgb(var(--pp-primary-500)); background: rgb(var(--pp-primary-500) / .1); }\n.pp657f21_choice input[type='radio'] { accent-color: rgb(var(--pp-primary-500)); margin-top: 3px; }\n.pp657f21_choiceTitle { display: block; font-size: 14px; font-weight: 500; line-height: 1.35; }\n.pp657f21_choiceDesc { display: block; margin-top: 2px; font-size: 10px; line-height: 14px; color: rgb(var(--pp-text-muted)); }\n\n/* \u906E\u7F69\u53EA\u538B\u4E00\u5C42\u534A\u900F\u660E\uFF1Abackdrop-filter \u5728\u6574\u5757\u89C6\u53E3\u4E0A\u505A\u6A21\u7CCA\uFF0C\u8FDC\u7A0B\u684C\u9762 / \u65E0 GPU \u7684\u673A\u5668\n   \u4F1A\u6389\u5230 1 \u5E27 1 \u79D2\uFF08\u771F\u673A\u5B9E\u6D4B\uFF09\uFF0C\u4E0D\u503C\u8FD9\u4E2A\u89C2\u611F\u3002 */\n.pp657f21_overlay {\n  position: fixed; inset: 0; z-index: 2000; display: flex;\n  align-items: center; justify-content: center;\n  background: rgba(17, 24, 39, .32);\n}\n.pp657f21_sheet {\n  width: min(600px, 92vw); max-height: 82vh; overflow: auto;\n  border-radius: 16px; padding: 18px 20px;\n  background: rgb(var(--pp-surface)); color: rgb(var(--pp-text));\n  border: 1px solid rgb(var(--pp-border));\n  box-shadow: 0 24px 60px rgba(0, 0, 0, .28);\n}\n/* \u6D6E\u5C42\u4E0E\u53F3\u680F\u7684\u5185\u5BB9\u533A\uFF1A\u8FB9\u8DDD\u5BF9\u9F50\u5E73\u53F0\u7684\u9875\u9762\u5185\u6EDA\u52A8\u533A\uFF08p-4\uFF09 */\n.pp657f21_pane { padding: 16px 16px 20px; }\n\n/* \u2500\u2500 \u9996\u9875\uFF1A\u5B9E\u4F8B\u5217\u8868\uFF08\u4E00\u5C4F\u770B\u5168\uFF0C\u70B9\u8FDB\u53BB\u624D\u662F\u8BE6\u60C5\uFF09 \u2500\u2500 */\n.pp657f21_list { display: flex; flex-direction: column; gap: 8px; }\n.pp657f21_item {\n  display: flex; align-items: center; gap: 10px; width: 100%;\n  padding: 10px 12px; border-radius: 12px; cursor: pointer; text-align: left;\n  border: 1px solid rgb(var(--pp-border)); background: rgb(var(--pp-surface));\n  font: inherit; color: rgb(var(--pp-text));\n  transition: background .12s ease, border-color .12s ease;\n}\n.pp657f21_item:hover { background: rgb(var(--pp-elevated)); }\n.pp657f21_itemBody { display: block; min-width: 0; flex: 1; }\n.pp657f21_itemName {\n  display: block; font-size: 14px; font-weight: 550; line-height: 1.35;\n  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;\n}\n.pp657f21_itemMeta {\n  display: block; margin-top: 2px; font-size: 12px; line-height: 1.4;\n  color: rgb(var(--pp-text-muted)); overflow: hidden; text-overflow: ellipsis; white-space: nowrap;\n}\n.pp657f21_itemAvatar {\n  width: 36px; height: 36px; flex: none; overflow: hidden;\n  display: grid; place-items: center;\n  border-radius: 12px;\n  background: rgb(var(--pp-primary-500) / .1);\n  box-shadow: 0 0 0 2px rgb(var(--pp-primary-500) / .2);\n  color: rgb(var(--pp-primary-400));\n}\n/* \u5217\u8868\u5934\u50CF\u7684\u56FE\u7247\u540C\u6837\u8D70 .avatarImg\uFF08\u7EDD\u5BF9\u5B9A\u4F4D + \u52A0\u8F7D\u524D\u900F\u660E\uFF09 */\n.pp657f21_chevron { flex: none; color: rgb(var(--pp-text-muted)); }\n/* \u5217\u8868\u91CC\u7684\u72B6\u6001\u5FBD\u7AE0\u6536\u6210\u5C0F pill\uFF1A\u8BE6\u60C5\u9875\u90A3\u5F20\u6302\u724C\u7684\u5706\u89D2\u4E0E\u5185\u8FB9\u8DDD\u5728\u8FD9\u513F\u4F1A\u9876\u6389\u6574\u884C */\n.pp657f21_item .pp657f21_badge {\n  flex: none; font-size: 10px; line-height: 14px;\n  padding: 1px 8px; border-radius: 999px;\n}\n\n/* \u5934\u50CF\u91CC\u6CA1\u6709\u56FE\u65F6\u7528\u5E73\u53F0\u90A3\u4E2A\u673A\u5668\u4EBA\u56FE\u6807\uFF0842% \u5C3A\u5BF8\uFF09\uFF0C\u4E0D\u662F\u540D\u5B57\u9996\u5B57 */\n.pp657f21_botIcon { width: 42%; height: 42%; color: rgb(var(--pp-primary-400)); }\n.pp657f21_itemAvatar .pp657f21_botIcon { width: 58%; height: 58%; }\n\n/* \u8BE6\u60C5\u9875\u8FD4\u56DE\uFF1A\u5E73\u53F0\u9875\u9762\u91CC\u90A3\u9897\u5B89\u9759\u7684\u540E\u9000\u952E\uFF0814px muted\uFF0Chover \u53D8\u6B63\u6587\u8272\uFF09 */\n.pp657f21_back {\n  display: inline-flex; align-items: center; gap: 6px;\n  margin-bottom: 14px; padding: 0; border: 0; background: none; cursor: pointer;\n  font: inherit; font-size: 14px; color: rgb(var(--pp-text-muted));\n  transition: color .12s ease;\n}\n.pp657f21_back:hover { color: rgb(var(--pp-text)); }\n\n";
injectStyles("panel-657f21", css);
var panel_default = { "root": "pp657f21_root", "sheet": "pp657f21_sheet", "pane": "pp657f21_pane", "head": "pp657f21_head", "title": "pp657f21_title", "sub": "pp657f21_sub", "spacer": "pp657f21_spacer", "btn": "pp657f21_btn", "footerRail": "pp657f21_footerRail", "btnPrimary": "pp657f21_btnPrimary", "btnDanger": "pp657f21_btnDanger", "cardWrap": "pp657f21_cardWrap", "card": "pp657f21_card", "tintLine": "pp657f21_tintLine", "tintWash": "pp657f21_tintWash", "cardRow": "pp657f21_cardRow", "row": "pp657f21_row", "identity": "pp657f21_identity", "main": "pp657f21_main", "avatar": "pp657f21_avatar", "itemAvatar": "pp657f21_itemAvatar", "avatarImg": "pp657f21_avatarImg", "avatarImgPending": "pp657f21_avatarImgPending", "prompt": "pp657f21_prompt", "avatarButton": "pp657f21_avatarButton", "avatarHint": "pp657f21_avatarHint", "avatarPreview": "pp657f21_avatarPreview", "badgeWrap": "pp657f21_badgeWrap", "badge": "pp657f21_badge", "badgeMint": "pp657f21_badgeMint", "badgeRose": "pp657f21_badgeRose", "badgeAccent": "pp657f21_badgeAccent", "badgeMuted": "pp657f21_badgeMuted", "name": "pp657f21_name", "status": "pp657f21_status", "statusHint": "pp657f21_statusHint", "stats": "pp657f21_stats", "stat": "pp657f21_stat", "statPrimary": "pp657f21_statPrimary", "statMint": "pp657f21_statMint", "statAccent": "pp657f21_statAccent", "statHead": "pp657f21_statHead", "statValue": "pp657f21_statValue", "section": "pp657f21_section", "label": "pp657f21_label", "body": "pp657f21_body", "meta": "pp657f21_meta", "frames": "pp657f21_frames", "frame": "pp657f21_frame", "frameName": "pp657f21_frameName", "frameSession": "pp657f21_frameSession", "frameStatus": "pp657f21_frameStatus", "dot": "pp657f21_dot", "dotOn": "pp657f21_dotOn", "dotErr": "pp657f21_dotErr", "chips": "pp657f21_chips", "chip": "pp657f21_chip", "panel": "pp657f21_panel", "hint": "pp657f21_hint", "panelLead": "pp657f21_panelLead", "opts": "pp657f21_opts", "opt": "pp657f21_opt", "optOn": "pp657f21_optOn", "optTitle": "pp657f21_optTitle", "optDesc": "pp657f21_optDesc", "optTag": "pp657f21_optTag", "subBlock": "pp657f21_subBlock", "fieldRow": "pp657f21_fieldRow", "fieldLabel": "pp657f21_fieldLabel", "field": "pp657f21_field", "search": "pp657f21_search", "pickList": "pp657f21_pickList", "pick": "pp657f21_pick", "pickOn": "pp657f21_pickOn", "pickHead": "pp657f21_pickHead", "pickTitle": "pp657f21_pickTitle", "pickTime": "pp657f21_pickTime", "pickId": "pp657f21_pickId", "actions": "pp657f21_actions", "err": "pp657f21_err", "note": "pp657f21_note", "empty": "pp657f21_empty", "divider": "pp657f21_divider", "entry": "pp657f21_entry", "choice": "pp657f21_choice", "choiceOn": "pp657f21_choiceOn", "choiceTitle": "pp657f21_choiceTitle", "choiceDesc": "pp657f21_choiceDesc", "overlay": "pp657f21_overlay", "list": "pp657f21_list", "item": "pp657f21_item", "itemBody": "pp657f21_itemBody", "itemName": "pp657f21_itemName", "itemMeta": "pp657f21_itemMeta", "chevron": "pp657f21_chevron", "botIcon": "pp657f21_botIcon", "back": "pp657f21_back" };

// src/client-http.ts
async function apiJson(path, init) {
  const res = await fetch(path, {
    headers: {
      accept: "application/json",
      ...init?.body === void 0 ? {} : { "content-type": "application/json" }
    },
    ...init
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = body.reason ?? detail;
    } catch {
    }
    throw new Error(detail || "HTTP " + res.status);
  }
  return await res.json();
}

// src/client-add-instance.tsx
var import_react = require("react");
var import_jsx_runtime = require("react/jsx-runtime");
function AddInstanceForm({ onCancel, onSaved }) {
  const uid = (0, import_react.useId)();
  const [baseUrl, setBaseUrl] = (0, import_react.useState)("");
  const [presets, setPresets] = (0, import_react.useState)([]);
  const [settingsError, setSettingsError] = (0, import_react.useState)(null);
  const [presetId, setPresetId] = (0, import_react.useState)("");
  const [workspaceTitle, setWorkspaceTitle] = (0, import_react.useState)("");
  const [token, setToken] = (0, import_react.useState)("");
  const [busy, setBusy] = (0, import_react.useState)(false);
  const [error, setError] = (0, import_react.useState)(null);
  const baseId = "perch-add-base-" + uid;
  const tokenId = "perch-add-token-" + uid;
  const presetIdAttr = "perch-add-preset-" + uid;
  const workspaceId = "perch-add-workspace-" + uid;
  (0, import_react.useEffect)(() => {
    let alive = true;
    void apiJson("/copree-perch/settings").then((result) => {
      if (!alive) return;
      setBaseUrl(typeof result.baseUrl === "string" ? result.baseUrl : "");
      setPresets(Array.isArray(result.presets) ? result.presets : []);
    }).catch((reason) => {
      if (alive) setSettingsError(reason instanceof Error ? reason.message : String(reason));
    });
    return () => {
      alive = false;
    };
  }, []);
  const submit = async () => {
    if (busy || token.trim() === "") return;
    setBusy(true);
    setError(null);
    try {
      const result = await apiJson("/copree-perch/instances", {
        method: "POST",
        body: JSON.stringify({
          token: token.trim(),
          presetId,
          workspaceTitle: workspaceTitle.trim()
        })
      });
      setToken("");
      await onSaved(result.key ?? "");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  };
  return /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", { className: panel_default.root, children: [
    /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", { className: panel_default.head, children: [
      /* @__PURE__ */ (0, import_jsx_runtime.jsx)("span", { className: panel_default.title, children: "\u6DFB\u52A0 AI" }),
      /* @__PURE__ */ (0, import_jsx_runtime.jsx)("span", { className: panel_default.spacer }),
      /* @__PURE__ */ (0, import_jsx_runtime.jsx)("button", { type: "button", className: panel_default.btn, disabled: busy, onClick: onCancel, children: "\u8FD4\u56DE" })
    ] }),
    /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("section", { className: panel_default.panel, children: [
      /* @__PURE__ */ (0, import_jsx_runtime.jsx)("p", { className: panel_default.hint + " " + panel_default.panelLead, children: "\u5728 Copree \u5BF9\u5E94 AI \u7684\u300C\u5916\u9A7B\u300D\u9875\u7B7E\u521B\u5EFA\u5916\u9A7B\uFF0C\u590D\u5236\u4EE4\u724C\u5E76\u586B\u5165\u3002\u4EE4\u724C\u53EA\u4FDD\u5B58\u5728\u5BBF\u4E3B\u4FA7\uFF0C\u4FDD\u5B58\u540E\u4E0D\u518D\u663E\u793A\u3002" }),
      /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", { className: panel_default.fieldRow, children: [
        /* @__PURE__ */ (0, import_jsx_runtime.jsx)("label", { className: panel_default.fieldLabel, htmlFor: baseId, children: "Copree \u5730\u5740\uFF08\u7EDF\u4E00\uFF09" }),
        /* @__PURE__ */ (0, import_jsx_runtime.jsx)(
          "input",
          {
            id: baseId,
            className: panel_default.field,
            value: baseUrl === "" ? "\u8BFB\u53D6\u4E2D\u2026" : baseUrl,
            readOnly: true
          }
        ),
        /* @__PURE__ */ (0, import_jsx_runtime.jsx)("span", { className: panel_default.hint, children: settingsError === null ? "\u6240\u6709 AI \u5171\u7528\u8FD9\u4E00\u4E2A\u5730\u5740\uFF0C\u53EF\u5728\u8BBE\u7F6E\u9875\u300C\u6816\u6728\u300D\u5206\u533A\u4FEE\u6539\uFF1B\u53EF\u7C98\u8D34 Copree \u5916\u9A7B\u9875\u9762\u7ED9\u51FA\u7684 MCP \u5730\u5740\u3002" : "\u8BFB\u53D6\u7EDF\u4E00\u5730\u5740\u5931\u8D25\uFF1A" + settingsError + "\u3002\u4FDD\u5B58\u65F6\u5BBF\u4E3B\u4ECD\u4F7F\u7528\u8BBE\u7F6E\u9875\u91CC\u7684\u7EDF\u4E00\u5730\u5740\u3002" })
      ] }),
      /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", { className: panel_default.fieldRow, children: [
        /* @__PURE__ */ (0, import_jsx_runtime.jsx)("label", { className: panel_default.fieldLabel, htmlFor: tokenId, children: "\u5916\u9A7B\u4EE4\u724C" }),
        /* @__PURE__ */ (0, import_jsx_runtime.jsx)(
          "input",
          {
            id: tokenId,
            className: panel_default.field,
            type: "password",
            value: token,
            placeholder: "cpe_\u2026",
            autoComplete: "off",
            spellCheck: false,
            onChange: (event) => {
              setToken(event.target.value);
            },
            onKeyDown: (event) => {
              if (event.key === "Enter") void submit();
            }
          }
        ),
        /* @__PURE__ */ (0, import_jsx_runtime.jsx)("span", { className: panel_default.hint, children: "\u4EE4\u724C\u4EE5 cpe_ \u5F00\u5934\uFF1B\u660E\u6587\u53EA\u5728 Copree \u521B\u5EFA\u5916\u9A7B\u65F6\u663E\u793A\u4E00\u6B21\u3002" })
      ] }),
      /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", { className: panel_default.fieldRow, children: [
        /* @__PURE__ */ (0, import_jsx_runtime.jsx)("label", { className: panel_default.fieldLabel, htmlFor: presetIdAttr, children: "\u6A21\u5F0F" }),
        /* @__PURE__ */ (0, import_jsx_runtime.jsxs)(
          "select",
          {
            id: presetIdAttr,
            className: panel_default.field,
            value: presetId,
            onChange: (event) => {
              setPresetId(event.target.value);
            },
            children: [
              /* @__PURE__ */ (0, import_jsx_runtime.jsx)("option", { value: "", children: "\u9ED8\u8BA4" }),
              presets.map((preset) => /* @__PURE__ */ (0, import_jsx_runtime.jsx)("option", { value: preset.id, children: preset.name === preset.id ? preset.id : preset.name + "\uFF08" + preset.id + "\uFF09" }, preset.id))
            ]
          }
        ),
        /* @__PURE__ */ (0, import_jsx_runtime.jsx)("span", { className: panel_default.hint, children: "\u65B0\u5EFA\u5BF9\u8BDD\u4F7F\u7528\u6B64\u6A21\u5F0F\uFF1B\u300C\u9ED8\u8BA4\u300D\u6CBF\u7528 DSH \u5F53\u524D\u9ED8\u8BA4\u6A21\u5F0F\u3002\u5DF2\u6709\u5BF9\u8BDD\u4E0D\u6539\u6A21\u5F0F\u3002" })
      ] }),
      /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", { className: panel_default.fieldRow, children: [
        /* @__PURE__ */ (0, import_jsx_runtime.jsx)("label", { className: panel_default.fieldLabel, htmlFor: workspaceId, children: "\u5DE5\u4F5C\u533A\u540D\u79F0" }),
        /* @__PURE__ */ (0, import_jsx_runtime.jsx)(
          "input",
          {
            id: workspaceId,
            className: panel_default.field,
            value: workspaceTitle,
            placeholder: "\u7559\u7A7A\u4F7F\u7528\u5E73\u53F0 AI \u540D",
            spellCheck: false,
            onChange: (event) => {
              setWorkspaceTitle(event.target.value);
            }
          }
        ),
        /* @__PURE__ */ (0, import_jsx_runtime.jsx)("span", { className: panel_default.hint, children: "\u5DE5\u4F5C\u533A\u6807\u9898\uFF1B\u65B0\u5EFA\u5BF9\u8BDD\u81EA\u52A8\u547D\u540D\u4E3A\u300CAI \u540D \xB7 \u5E27\u6807\u7B7E\u300D\u6216\u300CAI \u540D \xB7 \u5355\u4F1A\u8BDD\u300D\u3002" })
      ] }),
      /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", { className: panel_default.actions, children: [
        /* @__PURE__ */ (0, import_jsx_runtime.jsx)(
          "button",
          {
            type: "button",
            className: panel_default.btn + " " + panel_default.btnPrimary,
            disabled: busy || token.trim() === "",
            onClick: () => {
              void submit();
            },
            children: busy ? "\u6B63\u5728\u9A8C\u8BC1\u5E76\u63A5\u5165\u2026" : "\u6DFB\u52A0\u5E76\u63A5\u5165"
          }
        ),
        error === null ? /* @__PURE__ */ (0, import_jsx_runtime.jsx)("span", { className: panel_default.note, children: "\u4FDD\u5B58\u540E\u7ACB\u5373\u542F\u52A8\uFF0C\u65E0\u9700\u91CD\u542F DSH" }) : /* @__PURE__ */ (0, import_jsx_runtime.jsx)("span", { className: panel_default.err, children: error })
      ] })
    ] })
  ] });
}

// src/use-element-width.ts
var import_react2 = require("react");
function useElementWidth() {
  const [width, setWidth] = (0, import_react2.useState)(0);
  const observerRef = (0, import_react2.useRef)(null);
  (0, import_react2.useEffect)(() => () => observerRef.current?.disconnect(), []);
  const ref = (0, import_react2.useCallback)((node) => {
    observerRef.current?.disconnect();
    observerRef.current = null;
    if (node === null) return;
    const observer = new ResizeObserver((entries) => {
      const entry = entries[0];
      if (entry !== void 0) setWidth(entry.contentRect.width);
    });
    observer.observe(node);
    observerRef.current = observer;
    setWidth(node.getBoundingClientRect().width);
  }, []);
  return [ref, width];
}

// src/copy.ts
var SESSION_LIST_UNAVAILABLE = "\u4F1A\u8BDD\u5217\u8868\u6682\u4E0D\u53EF\u7528\uFF08\u5BBF\u4E3B\u7248\u672C\u8F83\u65E7\uFF09\uFF1A\u91CD\u542F dsh-web \u540E\u91CD\u8BD5\uFF0C\u6216\u76F4\u63A5\u586B\u4F1A\u8BDD id\u3002";

// src/client.tsx
var import_jsx_runtime2 = require("react/jsx-runtime");
var CARD_TWO_COLUMN_MIN = 648;
var TITLE = "\u6816\u6728";
var BUILD_TAG = "v4";
var ENTRY_KEY = "copree-perch:entry";
var TAB_ID = "copree-perch-tab";
var TAB_KIND = "copree-perch";
function readEntry() {
  try {
    return globalThis.localStorage?.getItem(ENTRY_KEY) === "right-tab" ? "right-tab" : "overlay";
  } catch {
    return "overlay";
  }
}
function writeEntry(entry) {
  try {
    globalThis.localStorage?.setItem(ENTRY_KEY, entry);
  } catch {
  }
}
var SNAPSHOT_CACHE_KEY = "copree-perch:snapshots";
var SNAPSHOT_CACHE_VERSION = 1;
function readSnapshotCache() {
  try {
    const raw = globalThis.localStorage?.getItem(SNAPSHOT_CACHE_KEY);
    if (raw === null || raw === void 0) return {};
    const parsed = JSON.parse(raw);
    if (parsed.v !== SNAPSHOT_CACHE_VERSION || parsed.snapshots === void 0) return {};
    const out = {};
    for (const [key, value] of Object.entries(parsed.snapshots)) {
      if (value !== null && typeof value === "object") out[key] = value;
    }
    return out;
  } catch {
    return {};
  }
}
function writeSnapshotCache(snapshots) {
  try {
    const payload = {
      v: SNAPSHOT_CACHE_VERSION,
      at: (/* @__PURE__ */ new Date()).toISOString(),
      snapshots
    };
    globalThis.localStorage?.setItem(SNAPSHOT_CACHE_KEY, JSON.stringify(payload));
  } catch {
  }
}
var INSTANCES_CACHE_KEY = "copree-perch:instances";
var INSTANCES_CACHE_VERSION = 1;
function readInstancesCache() {
  try {
    const raw = globalThis.localStorage?.getItem(INSTANCES_CACHE_KEY);
    if (raw === null || raw === void 0) return [];
    const parsed = JSON.parse(raw);
    if (parsed.v !== INSTANCES_CACHE_VERSION || !Array.isArray(parsed.instances)) return [];
    return parsed.instances.filter((item) => item !== null && typeof item === "object" && typeof item.key === "string" && typeof item.statusPath === "string");
  } catch {
    return [];
  }
}
function writeInstancesCache(instances) {
  try {
    globalThis.localStorage?.setItem(
      INSTANCES_CACHE_KEY,
      JSON.stringify({ v: INSTANCES_CACHE_VERSION, instances })
    );
  } catch {
  }
}
function useInstances() {
  const [instances, setInstances] = (0, import_react3.useState)(readInstancesCache);
  const [snapshots, setSnapshots] = (0, import_react3.useState)(readSnapshotCache);
  const [error, setError] = (0, import_react3.useState)(null);
  const [busy, setBusy] = (0, import_react3.useState)(false);
  const [loaded, setLoaded] = (0, import_react3.useState)(false);
  const reload = (0, import_react3.useCallback)(async () => {
    setBusy(true);
    try {
      const list = await apiJson("/copree-perch/instances");
      setInstances(list.instances);
      writeInstancesCache(list.instances);
      const pairs = await Promise.all(list.instances.map(async (inst) => {
        try {
          const payload = await apiJson(inst.statusPath);
          return [inst.key, payload.snapshot];
        } catch {
          return void 0;
        }
      }));
      const fresh = Object.fromEntries(pairs.filter((pair) => pair !== void 0));
      setSnapshots((previous) => {
        const next = { ...previous, ...fresh };
        const alive = new Set(list.instances.map((inst) => inst.key));
        for (const key of Object.keys(next)) {
          if (!alive.has(key)) delete next[key];
        }
        return next;
      });
      setError(null);
      setLoaded(true);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  }, []);
  (0, import_react3.useEffect)(() => {
    void reload();
  }, [reload]);
  (0, import_react3.useEffect)(() => {
    writeSnapshotCache(snapshots);
  }, [snapshots]);
  return { instances, snapshots, error, busy, loaded, reload };
}
var SESSION_LIST_KEY = "copree-perch:session-list";
function readSessionListCache() {
  try {
    const raw = globalThis.localStorage?.getItem(SESSION_LIST_KEY);
    if (raw === null || raw === void 0) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    const out = [];
    for (const item of parsed) {
      if (item === null || typeof item !== "object") continue;
      const record = item;
      if (typeof record.sessionId !== "string" || record.sessionId === "") continue;
      out.push({
        sessionId: record.sessionId,
        title: typeof record.title === "string" ? record.title : "",
        ...typeof record.cwd === "string" ? { cwd: record.cwd } : {},
        updatedAt: typeof record.updatedAt === "number" ? record.updatedAt : 0,
        running: record.running === true
      });
    }
    return out;
  } catch {
    return [];
  }
}
function writeSessionListCache(sessions) {
  try {
    globalThis.localStorage?.setItem(SESSION_LIST_KEY, JSON.stringify(sessions));
  } catch {
  }
}
function timeOf(ms) {
  return ms > 0 && ms < 1e12 ? ms * 1e3 : ms;
}
function relativeTime(ms) {
  const stamp = timeOf(ms);
  if (stamp <= 0) return "";
  const diff = Date.now() - stamp;
  if (diff < 6e4) return "\u521A\u521A";
  if (diff < 36e5) return Math.floor(diff / 6e4) + " \u5206\u949F\u524D";
  if (diff < 864e5) return Math.floor(diff / 36e5) + " \u5C0F\u65F6\u524D";
  if (diff < 7 * 864e5) return Math.floor(diff / 864e5) + " \u5929\u524D";
  const date = new Date(stamp);
  const pad = (value) => String(value).padStart(2, "0");
  return date.getFullYear() + "-" + pad(date.getMonth() + 1) + "-" + pad(date.getDate());
}
function useSessionList(enabled) {
  const [sessions, setSessions] = (0, import_react3.useState)(readSessionListCache);
  const [loading, setLoading] = (0, import_react3.useState)(false);
  const [loaded, setLoaded] = (0, import_react3.useState)(false);
  const [error, setError] = (0, import_react3.useState)(null);
  const reload = (0, import_react3.useCallback)(async () => {
    if (!enabled) return;
    setLoading(true);
    try {
      const payload = await apiJson("/copree-perch/sessions");
      const items = Array.isArray(payload.sessions) ? payload.sessions : [];
      setSessions(items);
      writeSessionListCache(items);
      setError(null);
    } catch (reason) {
      const message = reason instanceof Error ? reason.message : String(reason);
      setError(
        message === "Not Found" || message === "HTTP 404" ? SESSION_LIST_UNAVAILABLE : message
      );
    } finally {
      setLoading(false);
      setLoaded(true);
    }
  }, [enabled]);
  (0, import_react3.useEffect)(() => {
    void reload();
  }, [reload]);
  return { sessions, loading, loaded, error, reload };
}
var STATE_LABEL = {
  active: "\u5728\u7EBF",
  dnd: "\u52FF\u6270",
  inactive: "\u79BB\u7EBF",
  blocked: "\u5C01\u7981"
};
var SINGLE_REF = "*";
var AI_REF = "@ai";
var LANDING_LABEL = {
  "per-frame": "\u6BCF\u5E27\u4E00\u4E2A\u4F1A\u8BDD",
  single: "\u6240\u6709\u5E27\u5171\u7528\u4E00\u4E2A\u4F1A\u8BDD"
};
var FRAME_STATUS_LABEL = {
  idle: "\u7A7A\u95F2",
  running: "\u6295\u9012\u4E2D",
  error: "\u51FA\u9519"
};
function frameName(ref) {
  if (ref === SINGLE_REF) return "\u5168\u90E8\u5E27";
  if (ref === AI_REF) return "AI \u7EA7";
  if (ref.startsWith("group:")) return "\u7FA4\u804A " + ref.slice("group:".length);
  if (ref.startsWith("dm:")) return "\u79C1\u804A";
  return ref;
}
var SESSION_CACHE_KEY = "copree-perch:sessions";
function readSessionCache() {
  try {
    const raw = globalThis.localStorage?.getItem(SESSION_CACHE_KEY);
    if (raw === null || raw === void 0) return {};
    const parsed = JSON.parse(raw);
    if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) return {};
    const out = {};
    for (const [key, value] of Object.entries(parsed)) {
      if (typeof value === "string") out[key] = value;
    }
    return out;
  } catch {
    return {};
  }
}
function writeSessionCache(key, sessionId) {
  try {
    const next = { ...readSessionCache(), [key]: sessionId };
    globalThis.localStorage?.setItem(SESSION_CACHE_KEY, JSON.stringify(next));
  } catch {
  }
}
function avatarSrc(snapshot, key) {
  const url = snapshot?.agentAvatarUrl;
  if (url === void 0 || url === "") return void 0;
  const marker = "/download-avatar/";
  const at = url.indexOf(marker);
  if (at < 0) return url;
  const filename = url.slice(at + marker.length);
  if (!/^[A-Za-z0-9][A-Za-z0-9._-]*$/.test(filename)) return url;
  return `/${key}/avatar?file=${encodeURIComponent(filename)}`;
}
function BotIcon() {
  return /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)(
    "svg",
    {
      className: panel_default.botIcon,
      viewBox: "0 0 24 24",
      fill: "none",
      stroke: "currentColor",
      strokeWidth: 2,
      strokeLinecap: "round",
      strokeLinejoin: "round",
      "aria-hidden": true,
      children: [
        /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("path", { d: "M12 8V4H8" }),
        /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("rect", { width: "16", height: "12", x: "4", y: "8", rx: "2" }),
        /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("path", { d: "M2 14h2" }),
        /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("path", { d: "M20 14h2" }),
        /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("path", { d: "M15 13v2" }),
        /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("path", { d: "M9 13v2" })
      ]
    }
  );
}
function BackIcon() {
  return /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)(
    "svg",
    {
      width: 18,
      height: 18,
      viewBox: "0 0 24 24",
      fill: "none",
      stroke: "currentColor",
      strokeWidth: 2,
      strokeLinecap: "round",
      strokeLinejoin: "round",
      "aria-hidden": true,
      children: [
        /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("path", { d: "m12 19-7-7 7-7" }),
        /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("path", { d: "M19 12H5" })
      ]
    }
  );
}
function ChevronIcon() {
  return /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(
    "svg",
    {
      className: panel_default.chevron,
      width: 16,
      height: 16,
      viewBox: "0 0 24 24",
      fill: "none",
      stroke: "currentColor",
      strokeWidth: 2,
      strokeLinecap: "round",
      strokeLinejoin: "round",
      "aria-hidden": true,
      children: /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("path", { d: "m9 18 6-6-6-6" })
    }
  );
}
var BAD_AVATAR_KEY = "copree-perch:bad-avatars";
var badAvatars;
function readBadAvatars() {
  if (badAvatars !== void 0) return badAvatars;
  try {
    const raw = globalThis.localStorage?.getItem(BAD_AVATAR_KEY);
    const parsed = raw === null || raw === void 0 ? [] : JSON.parse(raw);
    badAvatars = new Set(
      Array.isArray(parsed) ? parsed.filter((item) => typeof item === "string" && !item.startsWith("/")) : []
    );
  } catch {
    badAvatars = /* @__PURE__ */ new Set();
  }
  return badAvatars;
}
function saveBadAvatars() {
  if (badAvatars === void 0) return;
  try {
    const items = [...badAvatars].slice(-50);
    globalThis.localStorage?.setItem(BAD_AVATAR_KEY, JSON.stringify(items));
  } catch {
  }
}
function isBadAvatar(url) {
  return url !== void 0 && url !== "" && readBadAvatars().has(url);
}
function markBadAvatar(url) {
  if (url === void 0 || url === "") return;
  if (url.startsWith("/")) return;
  readBadAvatars().add(url);
  saveBadAvatars();
}
function clearBadAvatar(url) {
  if (url === void 0 || url === "" || badAvatars === void 0) return;
  if (badAvatars.delete(url)) saveBadAvatars();
}
function Avatar({ name, url, size = "md" }) {
  const [broken, setBroken] = (0, import_react3.useState)(() => isBadAvatar(url));
  const [ready, setReady] = (0, import_react3.useState)(false);
  (0, import_react3.useEffect)(() => {
    setBroken(isBadAvatar(url));
    setReady(false);
  }, [url]);
  const show = url !== void 0 && url !== "" && !broken;
  return /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("span", { className: size === "sm" ? panel_default.itemAvatar : panel_default.avatar, title: name, children: [
    !(show && ready) && /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(BotIcon, {}),
    show ? /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(
      "img",
      {
        className: panel_default.avatarImg + (ready ? "" : " " + panel_default.avatarImgPending),
        src: url,
        alt: "",
        onLoad: () => {
          clearBadAvatar(url);
          setReady(true);
        },
        onError: () => {
          markBadAvatar(url);
          setBroken(true);
        }
      }
    ) : null
  ] });
}
function badgeOf(snapshot, busy = false) {
  if (snapshot?.lastError !== void 0) return { cls: panel_default.badgeRose, label: "\u6700\u8FD1\u51FA\u9519" };
  if (snapshot === void 0) return { cls: panel_default.badgeMuted, label: busy ? "\u8FDE\u63A5\u4E2D" : "\u672A\u8FDE\u4E0A" };
  const state = snapshot.agentState ?? "active";
  const label = STATE_LABEL[state] ?? state;
  if (state === "dnd") return { cls: panel_default.badgeRose, label };
  if (state === "blocked") return { cls: panel_default.badgeAccent, label };
  if (state === "inactive") return { cls: panel_default.badgeMuted, label };
  return { cls: panel_default.badgeMint, label };
}
function TintedBox({ stacked, body, foot, rootRef }) {
  return /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.cardWrap, children: /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("div", { ref: rootRef, className: panel_default.card, children: [
    /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.tintLine, "aria-hidden": true }),
    /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.tintWash, "aria-hidden": true }),
    /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.cardRow + (stacked ? "" : " " + panel_default.row), children: body }),
    foot === void 0 ? null : /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.prompt, children: foot })
  ] }) });
}
var STAT_TONE = {
  primary: panel_default.stat + " " + panel_default.statPrimary,
  mint: panel_default.stat + " " + panel_default.statMint,
  accent: panel_default.stat + " " + panel_default.statAccent
};
function Stat({ tone, label, icon, value }) {
  return /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("div", { className: STAT_TONE[tone], children: [
    /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("div", { className: panel_default.statHead, children: [
      icon,
      label
    ] }),
    /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.statValue, children: value })
  ] });
}
var ICON_ATTR = {
  width: 12,
  height: 12,
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 2,
  strokeLinecap: "round",
  strokeLinejoin: "round",
  "aria-hidden": true
};
function IconStack() {
  return /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("svg", { ...ICON_ATTR, children: [
    /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("path", { d: "m12 2 10 5-10 5L2 7l10-5Z" }),
    /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("path", { d: "m2 17 10 5 10-5" }),
    /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("path", { d: "m2 12 10 5 10-5" })
  ] });
}
function IconMessage() {
  return /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("svg", { ...ICON_ATTR, children: /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("path", { d: "M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" }) });
}
function IconWrench() {
  return /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("svg", { ...ICON_ATTR, children: /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("path", { d: "M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z" }) });
}
function InstanceCard({
  inst,
  snapshot,
  busy,
  onSaved,
  onRemoved
}) {
  const [cardRef, cardWidth] = useElementWidth();
  const stacked = cardWidth > 0 ? cardWidth < CARD_TWO_COLUMN_MIN : false;
  const currentLanding = snapshot?.landing ?? inst.landing;
  const currentSessionId = snapshot?.sessionId ?? readSessionCache()[inst.key] ?? inst.sessionId ?? "";
  const [landing, setLanding] = (0, import_react3.useState)(currentLanding);
  const [sessionId, setSessionId] = (0, import_react3.useState)(currentSessionId);
  const [source, setSource] = (0, import_react3.useState)(currentSessionId === "" ? "new" : "existing");
  const [message, setMessage] = (0, import_react3.useState)(null);
  const [notice, setNotice] = (0, import_react3.useState)(null);
  const [saving, setSaving] = (0, import_react3.useState)(false);
  const [savedFlash, setSavedFlash] = (0, import_react3.useState)(false);
  const [query, setQuery] = (0, import_react3.useState)("");
  const [avatarOpen, setAvatarOpen] = (0, import_react3.useState)(false);
  const [avatarFile, setAvatarFile] = (0, import_react3.useState)(null);
  const [avatarPreview, setAvatarPreview] = (0, import_react3.useState)(null);
  const [avatarBusy, setAvatarBusy] = (0, import_react3.useState)(false);
  const [avatarError, setAvatarError] = (0, import_react3.useState)(null);
  const avatarInput = (0, import_react3.useRef)(null);
  const [removeConfirm, setRemoveConfirm] = (0, import_react3.useState)(false);
  const [removeBusy, setRemoveBusy] = (0, import_react3.useState)(false);
  const [removeError, setRemoveError] = (0, import_react3.useState)(null);
  const { sessions, loading, loaded, error } = useSessionList(landing === "single" && source === "existing");
  const keyword = query.trim().toLowerCase();
  const ranked = sessions.filter((option) => keyword === "" || (option.title + " " + option.sessionId).toLowerCase().includes(keyword)).sort((a, b) => timeOf(b.updatedAt) - timeOf(a.updatedAt));
  const visibleSessions = ranked.slice(0, 12);
  const sessionInputId = "perch-session-" + inst.key.replace(/[^a-zA-Z0-9_-]/g, "-");
  (0, import_react3.useEffect)(() => {
    setLanding(currentLanding);
    setSessionId(currentSessionId);
    setSource(currentSessionId === "" ? "new" : "existing");
  }, [currentLanding, currentSessionId]);
  const pickAvatar = (file) => {
    if (avatarPreview !== null) URL.revokeObjectURL(avatarPreview);
    setAvatarFile(file);
    setAvatarPreview(file === null ? null : URL.createObjectURL(file));
    setAvatarError(null);
  };
  const closeAvatar = () => {
    if (avatarBusy) return;
    pickAvatar(null);
    setAvatarOpen(false);
  };
  (0, import_react3.useEffect)(() => () => {
    if (avatarPreview !== null) URL.revokeObjectURL(avatarPreview);
  }, [avatarPreview]);
  const removeInstance = async () => {
    if (removeBusy) return;
    setRemoveBusy(true);
    setRemoveError(null);
    try {
      await apiJson("/copree-perch/instances", {
        method: "DELETE",
        body: JSON.stringify({ key: inst.key })
      });
      onRemoved();
    } catch (reason) {
      setRemoveError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setRemoveBusy(false);
    }
  };
  const uploadAvatar = async () => {
    if (avatarFile === null || avatarBusy) return;
    setAvatarBusy(true);
    setAvatarError(null);
    try {
      const response = await fetch(inst.statusPath.replace(/\/status$/, "/avatar"), {
        method: "POST",
        headers: {
          "content-type": avatarFile.type || "image/png",
          accept: "application/json"
        },
        body: avatarFile
      });
      let reason = "";
      try {
        const body = await response.json();
        reason = body.reason ?? "";
      } catch {
      }
      if (!response.ok) throw new Error(reason || "HTTP " + response.status);
      pickAvatar(null);
      setAvatarOpen(false);
      onSaved();
    } catch (error2) {
      setAvatarError(error2 instanceof Error ? error2.message : String(error2));
    } finally {
      setAvatarBusy(false);
    }
  };
  (0, import_react3.useEffect)(() => {
    if (!savedFlash) return;
    const timer = setTimeout(() => {
      setSavedFlash(false);
    }, 2e3);
    return () => {
      clearTimeout(timer);
    };
  }, [savedFlash]);
  const wantsExisting = landing === "single" && source === "existing";
  const wantedSessionId = wantsExisting ? sessionId.trim() : "";
  const invalid = wantsExisting && wantedSessionId === "" ? "\u586B\u4F1A\u8BDD id\uFF0C\u6216\u9009\u300C\u65B0\u5EFA\u4F1A\u8BDD\u300D" : null;
  const dirty = landing !== currentLanding || wantedSessionId !== currentSessionId;
  const canSave = !saving && dirty && invalid === null;
  const save = async () => {
    if (!canSave) return;
    setSaving(true);
    setMessage(null);
    setNotice(null);
    try {
      const result = await apiJson(inst.configPath, {
        method: "POST",
        body: JSON.stringify({ landing, sessionId: wantedSessionId })
      });
      const actual = result.snapshot?.sessionId ?? wantedSessionId;
      writeSessionCache(inst.key, actual);
      setSavedFlash(true);
      if (result.warnings !== void 0 && result.warnings.length > 0) {
        setNotice(result.warnings.join(" "));
      }
      onSaved();
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setSaving(false);
    }
  };
  const frames = snapshot?.frames ?? [];
  const name = snapshot?.agentName ?? inst.agentName ?? inst.key;
  const groups = snapshot?.agentGroups ?? [];
  const agentId = snapshot?.agentId ?? inst.agentId;
  const badge = badgeOf(snapshot, busy);
  const identity = /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("div", { className: panel_default.identity, children: [
    /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)(
      "button",
      {
        type: "button",
        className: panel_default.avatarButton,
        title: "\u66F4\u6362\u5934\u50CF",
        onClick: () => {
          setAvatarOpen(true);
        },
        children: [
          /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(Avatar, { name, url: avatarSrc(snapshot, inst.key) }),
          /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.avatarHint, children: "\u66F4\u6362" })
        ]
      }
    ),
    /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.badgeWrap, children: /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.badge + " " + badge.cls, children: badge.label }) }),
    /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.name, children: name }),
    /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("div", { className: panel_default.status, title: "\u8FD9\u4EFD\u5916\u9A7B\u914D\u7F6E\u7684\u6807\u8BC6\uFF0C\u51B3\u5B9A\u6570\u636E\u76EE\u5F55\u4E0E\u65E5\u5FD7\u524D\u7F00", children: [
      /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.statusHint, children: "\u6807\u8BC6\uFF1A" }),
      inst.key
    ] })
  ] });
  const landingText = (LANDING_LABEL[currentLanding] ?? currentLanding) + (currentLanding === "single" && currentSessionId === "" ? "\uFF08\u65B0\u5EFA\uFF09" : "");
  const overview = /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("div", { className: panel_default.main, children: [
    /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("div", { className: panel_default.stats, children: [
      /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(Stat, { tone: "primary", icon: /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(IconStack, {}), label: "\u6E38\u6807", value: snapshot?.cursor ?? "\u2014" }),
      /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(Stat, { tone: "mint", icon: /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(IconMessage, {}), label: "\u5DF2\u5904\u7406", value: snapshot?.eventsProcessed ?? "\u2014" }),
      /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(Stat, { tone: "accent", icon: /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(IconWrench, {}), label: "\u5DE5\u5177", value: snapshot?.toolCount ?? "\u2014" })
    ] }),
    /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("div", { className: panel_default.section, children: [
      /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.label, children: "\u843D\u70B9" }),
      /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.body, children: landingText })
    ] }),
    /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("div", { className: panel_default.meta, children: [
      agentId === void 0 ? "AI \u8EAB\u4EFD\u672A\u77E5" : "AI #" + agentId,
      snapshot?.agentUserId === void 0 ? "" : " \xB7 \u7FA4\u5185 id " + snapshot.agentUserId,
      snapshot?.endpointId === void 0 ? "" : " \xB7 \u5916\u9A7B #" + snapshot.endpointId,
      " \xB7 \u5E27 " + frames.length
    ] }),
    groups.length === 0 ? null : /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.chips, children: groups.map((group) => /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.chip, title: group.name, children: group.name }, group.id)) })
  ] });
  const optionClass = (on) => panel_default.opt + (on ? " " + panel_default.optOn : "");
  const foot = /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)(import_jsx_runtime2.Fragment, { children: [
    /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("section", { className: panel_default.panel, children: [
      /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.label, children: "\u843D\u70B9" }),
      /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("p", { className: panel_default.hint, children: "\u65B0\u4E8B\u4EF6\u843D\u5230\u54EA\u6761\u4F1A\u8BDD\u3002\u4FEE\u6539\u540E\u4FDD\u5B58\uFF0C\u7ACB\u5373\u751F\u6548\u3002" }),
      /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("div", { className: panel_default.opts, children: [
        /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)(
          "button",
          {
            type: "button",
            className: optionClass(landing === "per-frame"),
            onClick: () => {
              setLanding("per-frame");
            },
            children: [
              /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.optTitle, children: LANDING_LABEL["per-frame"] }),
              /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.optDesc, children: "\u7FA4\u804A\u3001\u79C1\u804A\u5404\u5EFA\u4E00\u6761\u4F1A\u8BDD\uFF1B\u95F9\u949F\u3001\u597D\u53CB\u7533\u8BF7\u8FD9\u7C7B\u4E0D\u5F52\u5C5E\u4EFB\u4F55\u5E27\u7684\u4E8B\u4EF6\u843D\u5230 AI \u7EA7\u4F1A\u8BDD\u3002" }),
              currentLanding === "per-frame" ? /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.optTag, children: "\u751F\u6548\u4E2D" }) : null
            ]
          }
        ),
        /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)(
          "button",
          {
            type: "button",
            className: optionClass(landing === "single"),
            onClick: () => {
              setLanding("single");
            },
            children: [
              /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.optTitle, children: LANDING_LABEL.single }),
              /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.optDesc, children: "\u6240\u6709\u5E27\u4E0E\u65E0\u5E27\u4E8B\u4EF6\u90FD\u843D\u5230\u8FD9\u6761\u4F1A\u8BDD\uFF0C\u4E0A\u4E0B\u6587\u96C6\u4E2D\u5728\u4E00\u5904\u3002" }),
              currentLanding === "single" ? /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.optTag, children: "\u751F\u6548\u4E2D" }) : null
            ]
          }
        )
      ] }),
      landing === "single" ? /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("div", { className: panel_default.subBlock, children: [
        /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.fieldLabel, children: "\u4F1A\u8BDD\u6765\u6E90" }),
        /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("div", { className: panel_default.opts, children: [
          /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)(
            "button",
            {
              type: "button",
              className: optionClass(source === "new"),
              onClick: () => {
                setSource("new");
              },
              children: [
                /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.optTitle, children: "\u65B0\u5EFA\u4F1A\u8BDD" }),
                /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.optDesc, children: "\u4FDD\u5B58\u540E\u65B0\u5EFA\u4E00\u6761\u4F1A\u8BDD\uFF0C\u5E76\u6302\u5165\u5F53\u524D\u4F1A\u8BDD\u6240\u5C5E\u7684\u5DE5\u4F5C\u533A\uFF1B\u5F53\u524D\u65E0\u4F1A\u8BDD\u65F6\u6309\u914D\u7F6E\u521B\u5EFA\u5DE5\u4F5C\u533A\u3002\u6CBF\u7528\u5F53\u524D\u4F1A\u8BDD\u7684\u6A21\u5F0F\u3001\u6743\u9650\u4E0E\u6A21\u578B\uFF0C\u5E76\u5199\u5165\u6700\u8FD1\u4E8B\u4EF6\u6458\u8981\u3002" })
              ]
            }
          ),
          /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)(
            "button",
            {
              type: "button",
              className: optionClass(source === "existing"),
              onClick: () => {
                setSource("existing");
              },
              children: [
                /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.optTitle, children: "\u4F7F\u7528\u5DF2\u6709\u4F1A\u8BDD" }),
                /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.optDesc, children: "\u63A5\u5165\u4E00\u6761\u5DF2\u6709\u4F1A\u8BDD\uFF0C\u5176\u5185\u5BB9\u4FDD\u6301\u4E0D\u53D8\u3002\u4F1A\u8BDD\u987B\u5C5E\u4E8E\u5DF2\u6CE8\u518C\u5DE5\u4F5C\u533A\uFF0C\u540E\u7EED\u65B0\u5EFA\u4F1A\u8BDD\u6CBF\u7528\u8BE5\u5DE5\u4F5C\u533A\u3002\u6A21\u5F0F\u3001\u6743\u9650\u6216\u6A21\u578B\u4E0E\u5F53\u524D\u4F1A\u8BDD\u4E0D\u4E00\u81F4\u65F6\u62D2\u7EDD\u5207\u6362\u3002" })
              ]
            }
          )
        ] }),
        source === "existing" ? /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("div", { className: panel_default.fieldRow, children: [
          /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("label", { className: panel_default.fieldLabel, htmlFor: sessionInputId, children: "\u4F1A\u8BDD id" }),
          /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(
            "input",
            {
              id: sessionInputId,
              className: panel_default.field,
              value: sessionId,
              placeholder: "session-\u2026",
              spellCheck: false,
              onChange: (event) => {
                setSessionId(event.target.value);
              }
            }
          ),
          /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.hint, children: "\u4E5F\u53EF\u4ECE\u4E0B\u65B9\u5217\u8868\u9009\u62E9\u4E00\u6761 DSH \u73B0\u6709\u4F1A\u8BDD\u3002" }),
          /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(
            "input",
            {
              className: panel_default.field + " " + panel_default.search,
              value: query,
              placeholder: "\u6309\u6807\u9898\u6216\u4F1A\u8BDD id \u641C\u7D22",
              spellCheck: false,
              onChange: (event) => {
                setQuery(event.target.value);
              }
            }
          ),
          error === null ? null : /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("p", { className: panel_default.hint, children: error }),
          visibleSessions.length === 0 ? /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("p", { className: panel_default.hint, children: loading || !loaded ? "\u6B63\u5728\u8BFB\u53D6\u4F1A\u8BDD\u5217\u8868\u2026" : sessions.length === 0 ? "\u8FD8\u6CA1\u6709\u53EF\u9009\u7684\u4F1A\u8BDD\u3002" : "\u6CA1\u6709\u5339\u914D\u7684\u4F1A\u8BDD\u3002" }) : /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.pickList, children: visibleSessions.map((option) => /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)(
            "button",
            {
              type: "button",
              className: panel_default.pick + (option.sessionId === sessionId.trim() ? " " + panel_default.pickOn : ""),
              onClick: () => {
                setSessionId(option.sessionId);
              },
              children: [
                /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("span", { className: panel_default.pickHead, children: [
                  /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.pickTitle, children: option.title === "" ? "\u672A\u547D\u540D\u4F1A\u8BDD" : option.title }),
                  /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.pickTime, children: relativeTime(option.updatedAt) })
                ] }),
                /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.pickId, children: option.sessionId })
              ]
            },
            option.sessionId
          )) }),
          ranked.length > visibleSessions.length ? /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("p", { className: panel_default.hint, children: [
            "\u8FD8\u6709 ",
            ranked.length - visibleSessions.length,
            " \u6761\uFF0C\u641C\u7D22\u53EF\u7F29\u5C0F\u8303\u56F4\u3002"
          ] }) : null
        ] }) : null
      ] }) : null,
      /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("div", { className: panel_default.actions, children: [
        /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(
          "button",
          {
            type: "button",
            className: panel_default.btn + " " + panel_default.btnPrimary,
            disabled: !canSave,
            onClick: () => {
              void save();
            },
            children: saving ? "\u4FDD\u5B58\u4E2D\u2026" : savedFlash ? "\u5DF2\u4FDD\u5B58" : "\u4FDD\u5B58"
          }
        ),
        message === null ? /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.note, children: invalid ?? notice ?? "\u4FDD\u5B58\u540E\u7ACB\u5373\u751F\u6548" }) : /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.err, children: message })
      ] }),
      landing === "single" ? /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("p", { className: panel_default.hint, children: "\u5207\u6362\u4F1A\u8BDD\u4E0E\u65B0\u5EFA\u4F1A\u8BDD\u6CBF\u7528\u5F53\u524D\u4F1A\u8BDD\u6240\u5C5E\u7684\u5DE5\u4F5C\u533A\uFF0C\u5E76\u8FC1\u79FB\u6A21\u5F0F\u3001\u6743\u9650\u4E0E\u6A21\u578B\u3002DSH \u5355\u4F1A\u8BDD\u8BB0\u5FC6\u63D2\u4EF6\u6309\u4F1A\u8BDD\u4FDD\u5B58\u72B6\u6001\uFF0C\u4E0D\u968F\u4F1A\u8BDD\u8FC1\u79FB\uFF1B\u9700\u5728\u539F\u4F1A\u8BDD\u5355\u72EC\u5904\u7406\uFF0C\u6216\u5728\u65B0\u4F1A\u8BDD\u4E2D\u91CD\u65B0\u914D\u7F6E\u3002" }) : null
    ] }),
    /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("section", { className: panel_default.panel, children: [
      /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.label, children: "\u5E27" }),
      /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("p", { className: panel_default.hint, children: "\u5E27 = \u4E00\u5904\u4F1A\u6765\u6D88\u606F\u7684\u5730\u65B9\uFF08\u7FA4\u804A\u6216\u79C1\u804A\uFF09\u3002\u4E0B\u8868\u662F\u6BCF\u4E2A\u5E27\u5BF9\u5E94\u7684\u4F1A\u8BDD\u3002" }),
      frames.length === 0 ? /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("p", { className: panel_default.hint, children: "\u8FD8\u6CA1\u6709\u5E27\u3002\u6536\u5230\u7B2C\u4E00\u6761\u6D88\u606F\u540E\u5728\u6B64\u51FA\u73B0\u3002" }) : /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.frames, children: frames.map((frame) => /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("div", { className: panel_default.frame, children: [
        /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.dot + " " + (frame.status === "error" ? panel_default.dotErr : panel_default.dotOn) }),
        /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.frameName, children: frameName(frame.ref) }),
        /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.frameSession, title: frame.sessionId, children: frame.sessionId }),
        /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.frameStatus, children: FRAME_STATUS_LABEL[frame.status] ?? frame.status })
      ] }, frame.ref)) })
    ] })
  ] });
  const avatarDialog = avatarOpen ? /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.overlay, onClick: closeAvatar, children: /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("div", { className: panel_default.sheet, onClick: (event) => {
    event.stopPropagation();
  }, children: [
    /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.label, children: "\u66F4\u6362\u5934\u50CF" }),
    /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.avatarPreview, children: /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(Avatar, { name, url: avatarPreview ?? avatarSrc(snapshot, inst.key) }) }),
    /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("p", { className: panel_default.hint, children: "PNG / JPEG / WebP / GIF\uFF0C\u6700\u5927 10MB\u3002GIF \u4FDD\u7559\u52A8\u753B\uFF1B\u5176\u4F59\u683C\u5F0F\u5E73\u53F0\u4F1A\u7EDF\u4E00\u91CD\u7F16\u7801\u3002" }),
    /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("div", { className: panel_default.actions, children: [
      /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(
        "button",
        {
          type: "button",
          className: panel_default.btn,
          disabled: avatarBusy,
          onClick: () => {
            avatarInput.current?.click();
          },
          children: "\u9009\u62E9\u56FE\u7247"
        }
      ),
      /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(
        "input",
        {
          ref: avatarInput,
          type: "file",
          accept: "image/png,image/jpeg,image/webp,image/gif",
          hidden: true,
          onChange: (event) => {
            pickAvatar(event.target.files?.[0] ?? null);
            event.target.value = "";
          }
        }
      ),
      /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.spacer }),
      /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("button", { type: "button", className: panel_default.btn, disabled: avatarBusy, onClick: closeAvatar, children: "\u53D6\u6D88" }),
      /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(
        "button",
        {
          type: "button",
          className: panel_default.btn + " " + panel_default.btnPrimary,
          disabled: avatarFile === null || avatarBusy,
          onClick: () => {
            void uploadAvatar();
          },
          children: avatarBusy ? "\u4E0A\u4F20\u4E2D\u2026" : "\u4E0A\u4F20"
        }
      )
    ] }),
    avatarError === null ? null : /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("p", { className: panel_default.err, children: avatarError })
  ] }) }) : null;
  return /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)(import_jsx_runtime2.Fragment, { children: [
    /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(
      TintedBox,
      {
        stacked,
        rootRef: cardRef,
        body: /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)(import_jsx_runtime2.Fragment, { children: [
          identity,
          overview
        ] }),
        foot
      }
    ),
    /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("section", { className: panel_default.panel, children: [
      /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.label, children: "\u79FB\u9664\u63A5\u5165" }),
      /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("p", { className: panel_default.hint, children: "\u79FB\u9664\u540E DSH \u4E0D\u518D\u9A71\u52A8\u8FD9\u53EA AI\uFF1B\u672C\u5730\u6E38\u6807\u3001\u5E27\u8868\u4E0E\u4F1A\u8BDD\u4FDD\u7559\u5728\u6570\u636E\u76EE\u5F55\u3002" }),
      removeConfirm ? /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("div", { className: panel_default.actions, children: [
        /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(
          "button",
          {
            type: "button",
            className: panel_default.btn,
            disabled: removeBusy,
            onClick: () => {
              setRemoveConfirm(false);
              setRemoveError(null);
            },
            children: "\u53D6\u6D88"
          }
        ),
        /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(
          "button",
          {
            type: "button",
            className: panel_default.btn + " " + panel_default.btnDanger,
            disabled: removeBusy,
            onClick: () => {
              void removeInstance();
            },
            children: removeBusy ? "\u79FB\u9664\u4E2D\u2026" : "\u786E\u8BA4\u79FB\u9664"
          }
        ),
        removeError === null ? null : /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.err, children: removeError })
      ] }) : /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.actions, children: /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(
        "button",
        {
          type: "button",
          className: panel_default.btn,
          onClick: () => {
            setRemoveConfirm(true);
            setRemoveError(null);
          },
          children: "\u79FB\u9664\u63A5\u5165"
        }
      ) })
    ] }),
    avatarDialog
  ] });
}
function InstanceRow({ inst, snapshot, busy, onOpen }) {
  const name = snapshot?.agentName ?? inst.agentName ?? inst.key;
  const badge = badgeOf(snapshot, busy);
  const landing = snapshot?.landing ?? inst.landing;
  return /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("button", { type: "button", className: panel_default.item, onClick: onOpen, children: [
    /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(Avatar, { name, url: avatarSrc(snapshot, inst.key), size: "sm" }),
    /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("span", { className: panel_default.itemBody, children: [
      /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.itemName, children: name }),
      /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.itemMeta, children: (LANDING_LABEL[landing] ?? landing) + " \xB7 \u6E38\u6807 " + (snapshot?.cursor ?? "\u2014") })
    ] }),
    /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.badge + " " + badge.cls, children: badge.label }),
    /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(ChevronIcon, {})
  ] });
}
function EntryPicker() {
  const [entry, setEntry] = (0, import_react3.useState)(readEntry);
  const dirty = entry !== readEntry();
  return /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("div", { children: [
    /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("div", { className: panel_default.entry, children: [
      /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("label", { className: panel_default.choice + (entry === "overlay" ? " " + panel_default.choiceOn : ""), children: [
        /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(
          "input",
          {
            type: "radio",
            checked: entry === "overlay",
            onChange: () => {
              setEntry("overlay");
            }
          }
        ),
        /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("span", { children: [
          /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.choiceTitle, children: "\u4FA7\u680F\u6309\u94AE + \u6D6E\u5C42" }),
          /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.choiceDesc, children: "\u4ECE\u9875\u9762\u5E95\u90E8\u5F39\u51FA\uFF0C\u5173\u95ED\u5373\u6536\u8D77\uFF0C\u4E0D\u5E38\u9A7B" })
        ] })
      ] }),
      /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("label", { className: panel_default.choice + (entry === "right-tab" ? " " + panel_default.choiceOn : ""), children: [
        /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(
          "input",
          {
            type: "radio",
            checked: entry === "right-tab",
            onChange: () => {
              setEntry("right-tab");
            }
          }
        ),
        /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("span", { children: [
          /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.choiceTitle, children: "\u53F3\u680F\u5E38\u9A7B tab" }),
          /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.choiceDesc, children: "\u5E38\u9A7B\u53F3\u680F\uFF0C\u4E0E\u5176\u5B83\u9762\u677F\u5E76\u5217\uFF0C\u65E0\u9700\u6BCF\u6B21\u6253\u5F00" })
        ] })
      ] })
    ] }),
    /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("div", { className: panel_default.actions, children: [
      /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(
        "button",
        {
          type: "button",
          className: panel_default.btn + " " + panel_default.btnPrimary,
          disabled: !dirty,
          onClick: () => {
            writeEntry(entry);
            globalThis.location?.reload();
          },
          children: dirty ? "\u4FDD\u5B58\u5E76\u5237\u65B0" : "\u5F53\u524D\u5DF2\u9009"
        }
      ),
      /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.note, children: "\u4E8C\u9009\u4E00\uFF1B\u4FEE\u6539\u540E\u5237\u65B0\u9875\u9762\uFF0C\u65E0\u9700\u91CD\u542F" })
    ] })
  ] });
}
var SELECTED_KEY = "copree-perch:selected";
function readSelected() {
  try {
    return globalThis.localStorage?.getItem(SELECTED_KEY) ?? null;
  } catch {
    return null;
  }
}
function writeSelected(key) {
  try {
    if (key === null) globalThis.localStorage?.removeItem(SELECTED_KEY);
    else globalThis.localStorage?.setItem(SELECTED_KEY, key);
  } catch {
  }
}
function PerchBody({ compact = false }) {
  const { instances, snapshots, error, busy, loaded, reload } = useInstances();
  const [selected, setSelected] = (0, import_react3.useState)(readSelected);
  const [adding, setAdding] = (0, import_react3.useState)(false);
  (0, import_react3.useEffect)(() => {
    writeSelected(selected);
  }, [selected]);
  const current = selected === null ? void 0 : instances.find((inst) => inst.key === selected);
  (0, import_react3.useEffect)(() => {
    if (selected !== null && !busy && instances.length > 0 && current === void 0) setSelected(null);
  }, [selected, busy, instances.length, current]);
  if (adding) {
    return /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(
      AddInstanceForm,
      {
        onCancel: () => {
          setAdding(false);
        },
        onSaved: async (key) => {
          await reload();
          setAdding(false);
          if (key !== "") {
            setSelected(key);
            writeSelected(key);
          }
        }
      }
    );
  }
  if (current !== void 0) {
    return /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("div", { className: panel_default.root, children: [
      /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("button", { type: "button", className: panel_default.back, onClick: () => {
        setSelected(null);
      }, children: [
        /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(BackIcon, {}),
        TITLE
      ] }),
      /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(
        InstanceCard,
        {
          inst: current,
          snapshot: snapshots[current.key],
          busy,
          onSaved: () => {
            void reload();
          },
          onRemoved: () => {
            writeSelected(null);
            setSelected(null);
            void reload();
          }
        },
        current.key
      )
    ] });
  }
  return /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("div", { className: panel_default.root, children: [
    /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("div", { className: panel_default.head, children: [
      /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.title, style: compact ? { fontSize: 14 } : void 0, children: TITLE }),
      /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("span", { className: panel_default.sub, children: [
        BUILD_TAG,
        " \xB7 ",
        loaded || instances.length > 0 ? instances.length + " \u53EA AI" : "\u8BFB\u53D6\u4E2D\u2026"
      ] }),
      /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.spacer }),
      /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("button", { type: "button", className: panel_default.btn + " " + panel_default.btnPrimary, onClick: () => {
        setAdding(true);
      }, children: "\u6DFB\u52A0 AI" }),
      /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("button", { type: "button", className: panel_default.btn, disabled: busy, onClick: () => {
        void reload();
      }, children: busy && loaded ? "\u5237\u65B0\u4E2D\u2026" : "\u5237\u65B0" })
    ] }),
    error === null ? null : /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.err, children: error }),
    instances.length === 0 ? /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.empty, children: loaded ? /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)(import_jsx_runtime2.Fragment, { children: [
      "\u8FD8\u6CA1\u6709\u5DF2\u63A5\u5165\u7684 AI\u3002",
      /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("br", {}),
      "\u70B9\u51FB\u300C\u6DFB\u52A0 AI\u300D\uFF0C\u586B\u5165 Copree \u5916\u9A7B\u4EE4\u724C\u540E\u63A5\u5165\u3002"
    ] }) : "\u6B63\u5728\u8BFB\u53D6\u5B9E\u4F8B\u2026" }) : /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.list, children: instances.map((inst) => /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(
      InstanceRow,
      {
        inst,
        snapshot: snapshots[inst.key],
        busy,
        onOpen: () => {
          setSelected(inst.key);
        }
      },
      inst.key
    )) })
  ] });
}
function UnifiedAddressSection() {
  const [baseUrl, setBaseUrl] = (0, import_react3.useState)("");
  const [loaded, setLoaded] = (0, import_react3.useState)(false);
  const [busy, setBusy] = (0, import_react3.useState)(false);
  const [note, setNote] = (0, import_react3.useState)(null);
  const [error, setError] = (0, import_react3.useState)(null);
  (0, import_react3.useEffect)(() => {
    let alive = true;
    void apiJson("/copree-perch/settings").then((result) => {
      if (!alive) return;
      setBaseUrl(typeof result.baseUrl === "string" ? result.baseUrl : "");
      setLoaded(true);
    }).catch((reason) => {
      if (!alive) return;
      setError(reason instanceof Error ? reason.message : String(reason));
      setLoaded(true);
    });
    return () => {
      alive = false;
    };
  }, []);
  const save = async () => {
    const next = baseUrl.trim();
    if (busy || next === "") return;
    setBusy(true);
    setNote(null);
    setError(null);
    try {
      const result = await apiJson("/copree-perch/settings", {
        method: "POST",
        body: JSON.stringify({ baseUrl: next })
      });
      setBaseUrl(typeof result.baseUrl === "string" ? result.baseUrl : next);
      setNote(result.warnings !== void 0 && result.warnings.length > 0 ? "\u5DF2\u4FDD\u5B58\uFF1B" + result.warnings.join(" ") : "\u5DF2\u4FDD\u5B58\uFF0C\u6240\u6709\u5B9E\u4F8B\u5DF2\u4F7F\u7528\u65B0\u5730\u5740\u3002");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  };
  return /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)(import_jsx_runtime2.Fragment, { children: [
    /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.head, style: { marginBottom: 6 }, children: /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.title, style: { fontSize: 13.5 }, children: "Copree \u5730\u5740" }) }),
    /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("section", { className: panel_default.panel, children: [
      /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("p", { className: panel_default.hint + " " + panel_default.panelLead, children: "\u6240\u6709 AI \u5171\u7528\u8FD9\u4E00\u4E2A\u5730\u5740\u3002\u53EF\u586B Copree \u540E\u7AEF\u5730\u5740\uFF0C\u4E5F\u53EF\u76F4\u63A5\u7C98\u8D34 Copree \u5916\u9A7B\u9875\u9762\u7ED9\u51FA\u7684 MCP \u5730\u5740\uFF1B\u4FDD\u5B58\u65F6\u6362\u7B97\u4E3A\u670D\u52A1\u6839\u5730\u5740\u3002" }),
      /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("div", { className: panel_default.fieldRow, children: [
        /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("label", { className: panel_default.fieldLabel, htmlFor: "perch-unified-base", children: "\u7EDF\u4E00 Copree \u5730\u5740" }),
        /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(
          "input",
          {
            id: "perch-unified-base",
            className: panel_default.field,
            value: loaded ? baseUrl : "\u8BFB\u53D6\u4E2D\u2026",
            placeholder: "http://127.0.0.1:5228 \u6216 https://\u7AD9\u70B9/agent-endpoint/mcp",
            spellCheck: false,
            onChange: (event) => {
              setBaseUrl(event.target.value);
            }
          }
        ),
        /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.hint, children: "\u4FEE\u6539\u540E\u6240\u6709\u5B9E\u4F8B\u540C\u6B65\u65B0\u5730\u5740\u5E76\u91CD\u542F\u4E8B\u4EF6\u5FAA\u73AF\uFF1B\u6E38\u6807\u3001\u5E27\u8868\u4E0E\u4F1A\u8BDD\u4FDD\u6301\u4E0D\u53D8\u3002" })
      ] }),
      /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("div", { className: panel_default.actions, children: [
        /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(
          "button",
          {
            type: "button",
            className: panel_default.btn + " " + panel_default.btnPrimary,
            disabled: busy || !loaded || baseUrl.trim() === "",
            onClick: () => {
              void save();
            },
            children: busy ? "\u6B63\u5728\u4FDD\u5B58\u5E76\u91CD\u542F\u5B9E\u4F8B\u2026" : "\u4FDD\u5B58\u7EDF\u4E00\u5730\u5740"
          }
        ),
        error !== null ? /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.err, children: error }) : note !== null ? /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.note, children: note }) : /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.note, children: "\u4FDD\u5B58\u540E\u7ACB\u5373\u751F\u6548\uFF0C\u65E0\u9700\u91CD\u542F DSH" })
      ] })
    ] })
  ] });
}
function SettingsSection() {
  return /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)("div", { className: panel_default.root, children: [
    /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(PerchBody, {}),
    /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.divider }),
    /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(UnifiedAddressSection, {}),
    /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.divider }),
    /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.head, style: { marginBottom: 6 }, children: /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("span", { className: panel_default.title, style: { fontSize: 13.5 }, children: "\u5165\u53E3\u65B9\u5F0F" }) }),
    /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(EntryPicker, {})
  ] });
}
var overlay = { open: false, listeners: /* @__PURE__ */ new Set() };
function setOverlay(next) {
  overlay.open = next;
  for (const listener of overlay.listeners) listener();
}
function useOverlay() {
  const [, force] = (0, import_react3.useState)(0);
  (0, import_react3.useEffect)(() => {
    const listener = () => {
      force((value) => value + 1);
    };
    overlay.listeners.add(listener);
    return () => {
      overlay.listeners.delete(listener);
    };
  }, []);
  return overlay;
}
function PerchMark({ size = 16 }) {
  return /* @__PURE__ */ (0, import_jsx_runtime2.jsxs)(
    "svg",
    {
      width: size,
      height: size,
      viewBox: "0 0 16 16",
      fill: "none",
      stroke: "currentColor",
      strokeWidth: 1.5,
      strokeLinecap: "round",
      strokeLinejoin: "round",
      "aria-hidden": true,
      children: [
        /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("path", { d: "M8 14V8.5" }),
        /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("path", { d: "M8 8.5 5 6M8 8.5l3-2.5" }),
        /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("circle", { cx: "4", cy: "4.5", r: "1.8" }),
        /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("circle", { cx: "12", cy: "4.5", r: "1.8" }),
        /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("circle", { cx: "8", cy: "3", r: "1.8" })
      ]
    }
  );
}
function FooterButton({ wide }) {
  const state = useOverlay();
  const rail = wide === false;
  return /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(
    "button",
    {
      type: "button",
      className: rail ? panel_default.footerRail : panel_default.btn,
      title: TITLE,
      "aria-label": TITLE,
      onClick: () => {
        setOverlay(!state.open);
      },
      children: rail ? /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(PerchMark, {}) : TITLE
    }
  );
}
function OverlayPanel() {
  const state = useOverlay();
  (0, import_react3.useEffect)(() => {
    const onKey = (event) => {
      if (event.key === "Escape" && overlay.open) setOverlay(false);
    };
    globalThis.addEventListener?.("keydown", onKey);
    return () => {
      globalThis.removeEventListener?.("keydown", onKey);
    };
  }, []);
  if (!state.open) return null;
  return /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.overlay, onClick: () => {
    setOverlay(false);
  }, children: /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.sheet, onClick: (event) => {
    event.stopPropagation();
  }, children: /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(PerchBody, { compact: true }) }) });
}
function RightPane() {
  return /* @__PURE__ */ (0, import_jsx_runtime2.jsx)("div", { className: panel_default.pane, children: /* @__PURE__ */ (0, import_jsx_runtime2.jsx)(PerchBody, { compact: true }) });
}
function service(ctx, name) {
  try {
    return typeof ctx.get === "function" ? ctx.get(name) : void 0;
  } catch {
    return void 0;
  }
}
function mountOverlay(ctx) {
  ctx.slots.inject("sidebar.footer.action", () => ctx.slots.register(
    { name: "sidebar.footer.action", id: "copree-perch-entry", order: 6, label: () => TITLE },
    FooterButton
  ));
  ctx.slots.inject("shell.overlay", () => ctx.slots.register(
    { name: "shell.overlay", id: "copree-perch-panel", order: 36 },
    OverlayPanel
  ));
}
function mountRightTab(ctx) {
  const tabs = service(ctx, "sidebarRightTabs");
  if (tabs === void 0 || typeof tabs.register !== "function") {
    mountOverlay(ctx);
    return;
  }
  try {
    const already = typeof tabs.get === "function" ? tabs.get(TAB_ID) : void 0;
    if (already === void 0 || already === null) {
      tabs.register({
        id: TAB_ID,
        kind: TAB_KIND,
        title: () => TITLE,
        guide: [{
          id: "copree-perch:guide",
          order: 20,
          title: () => TITLE,
          description: () => "\u63A5\u5165\u7684 Copree AI\u3001\u843D\u70B9\u4E0E\u8FD0\u884C\u72B6\u6001"
        }]
      });
    }
  } catch (error) {
    console.warn("[copree-perch] \u53F3\u680F tab \u7C7B\u578B\u6CE8\u518C\u5931\u8D25\uFF0C\u9000\u56DE\u6D6E\u5C42\uFF1A", error);
    mountOverlay(ctx);
    return;
  }
  ctx.slots.inject("sidebar.right.pane.tab", () => ctx.slots.register(
    { name: "sidebar.right.pane.tab", key: TAB_ID, inject: () => ({}) },
    RightPane
  ));
  ctx.slots.inject("sidebar.right.pane.tab.title", () => ctx.slots.register(
    { name: "sidebar.right.pane.tab.title", key: TAB_ID },
    () => TITLE
  ));
}
var inject = ["slots"];
function apply(ctx) {
  ctx.slots.inject("settings.section", () => ctx.slots.register(
    { name: "settings.section", id: "copree-perch", order: 40, label: () => TITLE },
    SettingsSection
  ));
  if (readEntry() === "right-tab") mountRightTab(ctx);
  else mountOverlay(ctx);
}

return module.exports;
} });
