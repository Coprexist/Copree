// 维护公告：暂停服务弹窗与顶部温馨提示这两套文案。
//
// 从概览页搬出来的一次原因：概览是"现在要你处理的事"，公告文案是运营内容，
// 两件事挤在同一屏时，第一印象被一张表单占掉。开关仍在概览的维护卡上，
// 那里有一颗「编辑文案」直接跳到这页。

import MaintenanceMsgEditor from '../../../components/MaintenanceMsgEditor'

export default function MaintenanceAnnounceTab() {
  return <MaintenanceMsgEditor />
}
