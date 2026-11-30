import FollowupPanel from './FollowupPanel';
import type { FollowupPanelProps } from './memberFollowups';

export default function TechnicianFollowupPanel(props: FollowupPanelProps) {
  return <FollowupPanel {...props} role="technician"/>;
}
