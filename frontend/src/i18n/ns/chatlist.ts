/**
 * chatlist 命名空间字典（i18n 分区）
 *
 * 从原 translations.ts 主字典按 key 首个点分段拆出；本文件内 key 不带命名空间前缀，
 * 调用点写 t('chatlist:key')。字段内容与拆分前逐字节一致。
 */

import type { TranslationDict } from '../types'

export const chatlistZh: TranslationDict = {

  // ======================== 聊天侧边栏 / ChatSidebar ========================
  // 'chat' 是会话列表的总称（群聊 + 私信）；群聊分组的标题用 'groups'，不用 'chat' 指代群聊。
  'chat': '聊天',
  'groups': '群聊',
  'createGroup': '创建群聊',
  'dm': '私信',
  'noGroups': '暂无群聊',
  'noDMs': '暂无私信',
  'noMessages': '暂无消息',
  'atYou': '@你',
  'unreadDot': '未读',
  'menu': '菜单',
  'searchPlaceholder': '搜索群聊或私信…',
  'createNewGroup': '新建群聊',
  'createFirstGroup': '创建第一个群聊',
  'dndSuffix': '免打扰',
  'ai': 'AI',
  'pinned': '置顶',
  'loadFailed': '加载失败',
  'loadFailedHint': '网络或服务端没有响应',
  'retry': '重试',
}

export const chatlistEn: TranslationDict = {
  'chat': 'Chat',
  'groups': 'Groups',
  'createGroup': 'Create Group',
  'dm': 'DM',
  'noGroups': 'No groups',
  'noDMs': 'No messages',
  'noMessages': 'No messages',
  'atYou': '@you',
  'unreadDot': 'Unread',
  'menu': 'Menu',
  'searchPlaceholder': 'Search groups or messages...',
  'createNewGroup': 'New Group',
  'createFirstGroup': 'Create your first group',
  'dndSuffix': 'DND',
  'ai': 'AI',
  'pinned': 'Pinned',
  'loadFailed': 'Failed to load',
  'loadFailedHint': 'No response from the network or server',
  'retry': 'Retry',
}

export const chatlistJa: TranslationDict = {
  'chat': 'チャット',
  'groups': 'グループ',
  'createGroup': 'グループを作成',
  'dm': 'DM',
  'noGroups': 'グループがありません',
  'noDMs': 'DMがありません',
  'noMessages': 'メッセージがありません',
  'atYou': '@あなた',
  'unreadDot': '未読',
  'menu': 'メニュー',
  'searchPlaceholder': 'グループまたはDMを検索...',
  'createNewGroup': '新しいグループ',
  'createFirstGroup': '最初のグループを作成',
  'dndSuffix': 'おやすみ',
  'ai': 'AI',
  'pinned': 'ピン留め',
  'loadFailed': '読み込みに失敗しました',
  'loadFailedHint': 'ネットワークまたはサーバーから応答がありません',
  'retry': '再試行',
}
