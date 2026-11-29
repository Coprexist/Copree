import { useT } from '../i18n/I18nContext'

/**
 * 成员身份标签
 *
 * kind 由后端唯一派生（见 services/member_badges.py）：站内角色全员可判，
 * 通道管理身份只标在「服务这个群的通道所属 AI」身上——别人的 QQ 身份是内邀
 * 白名单拉不到的。这里**只做 kind → 文案/颜色**的映射，不写任何角色判断。
 */
type BadgeKind = 'group_owner' | 'group_admin' | 'channel_admin'

const META: Record<BadgeKind, { key: string; tone: string }> = {
  group_owner: { key: 'groupSettings:roleOwner', tone: 'accent' },
  group_admin: { key: 'groupSettings:roleAdmin', tone: 'primary' },
  channel_admin: { key: 'groupSettings:roleChannelAdmin', tone: 'mint' },
}

interface MemberBadgesProps {
  badges?: { kind: string }[]
}

export default function MemberBadges({ badges }: MemberBadgesProps) {
  const t = useT()
  const known = (badges ?? []).filter((b): b is { kind: BadgeKind } => b.kind in META)
  if (!known.length) {
    return <span className="text-3xs text-textMuted">{t('groupSettings:roleMember')}</span>
  }
  return (
    <>
      {known.map((b) => (
        <span key={b.kind} className={`chip chip-${META[b.kind].tone}`}>{t(META[b.kind].key)}</span>
      ))}
    </>
  )
}
