/**
 * releaseNotes 命名空间字典（i18n 分区）
 *
 * 「更新说明」面向管理员：这一版能做什么、升级前要知道什么。与 CHANGELOG 分工不同
 * （那是给维护者看的 change log），所以文案单独一个命名空间，不混进 update。
 *
 * 正文（markdown）保持中文、不进字典：自托管用户以中文为主，每版维护三份说明的成本
 * 不划算；这里只放界面上的标题、按钮、空态这些必须三语的小字。
 */

import type { TranslationDict } from '../types'

export const releaseNotesZh: TranslationDict = {
  'title': '更新说明',
  'upgraded': '从 {from} 升到 {to}',
  'releasedOn': '{date} 发布',
  'historyLabel': '版本历史',
  'selectVersion': '选择版本',
  'loading': '正在读取更新说明…',
  'unavailable': '暂时读不到更新说明',
  'noNotes': '这一版没有单独的更新说明',
  'noHistory': '还没有可查看的历史版本',
  'viewNotes': '更新说明',
  'viewHistory': '更新历史',
  'acknowledge': '知道了',
  'changelog': '完整变更',
}

export const releaseNotesEn: TranslationDict = {
  'title': 'Release notes',
  'upgraded': 'Upgraded from {from} to {to}',
  'releasedOn': 'Released {date}',
  'historyLabel': 'Version history',
  'selectVersion': 'Choose a version',
  'loading': 'Loading release notes…',
  'unavailable': 'Release notes are unavailable right now',
  'noNotes': 'This version has no separate release notes',
  'noHistory': 'No version history yet',
  'viewNotes': 'Release notes',
  'viewHistory': 'Version history',
  'acknowledge': 'Got it',
  'changelog': 'Full changelog',
}

export const releaseNotesJa: TranslationDict = {
  'title': '更新情報',
  'upgraded': '{from} から {to} へアップグレード',
  'releasedOn': '{date} 公開',
  'historyLabel': 'バージョン履歴',
  'selectVersion': 'バージョンを選択',
  'loading': '更新情報を読み込んでいます…',
  'unavailable': '更新情報を取得できません',
  'noNotes': 'このバージョンには個別の更新情報がありません',
  'noHistory': '表示できる履歴はまだありません',
  'viewNotes': '更新情報',
  'viewHistory': '更新履歴',
  'acknowledge': '確認しました',
  'changelog': '変更履歴の全体',
}
