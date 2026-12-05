import type { InspectionIssue } from '../api';

export type InspectionEntry = 'today' | 'missing' | 'actions' | 'progress';
export type InspectionStatus = InspectionIssue['status'];
export function needsVisit(status: InspectionStatus) {
  return status === 'fix' || status === 'retake';
}
export const inspectionLabels: Record<InspectionStatus, string> = {
  fix: '需整改', retake: '需补拍', reviewing: '复查中', unreviewed: '审核未完成', closed: '已结案',
};
