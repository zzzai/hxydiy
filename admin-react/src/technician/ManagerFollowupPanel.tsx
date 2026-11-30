import FollowupPanel from './FollowupPanel';
import type { FollowupPanelProps } from './memberFollowups';

export default function ManagerFollowupPanel(props: FollowupPanelProps) {
  return <FollowupPanel {...props} role="manager"/>;
}
