import { requestErrorMessage } from './requestError.ts';
import axios from 'axios';
import { installSessionGuards } from './apiSession.ts';
import { clearStaffSession, isStaleSessionError } from './wecomSession.ts';
import type { Page, TechnicianCustomerTask, CustomerSummary, CustomerHistoryItem, CustomerReviewItem, CustomerReportItem, CustomerReportDetail, CustomerTags } from './technicianCustomer.ts';
import type { MembershipExplanation } from './memberCards';
import type { LiveServicePositionMap, PositionOccupancy } from './servicePositions.ts';
import { getEntryLoginPath, isTechnicianEntry } from './auth.ts';
import { readActiveStaff, readActiveToken } from './staffSession.ts';
import type { TechnicianServiceReferenceResponse } from './technician/serviceReference.ts';

const API = '/api/v1/admin';
const API2 = '/api/v1/admin/v2';

export const client = axios.create({ baseURL: '/api/v1' });
installSessionGuards(client);

let apiErrorHandler: (message: string) => void = () => undefined;

export function setApiErrorHandler(handler: (message: string) => void) {
  apiErrorHandler = handler;
}

// Token management
const getToken = () => readActiveToken(localStorage);
const getStaff = () => readActiveStaff(localStorage);

client.interceptors.request.use((config) => {
  const token = getToken();
  if (token && !config.headers.Authorization) config.headers.Authorization = `Bearer ${token}`;
  return config;
}, undefined, { synchronous: true });

client.interceptors.response.use(
  (res) => res,
  (err) => {
    if (isStaleSessionError(err)) return Promise.reject(err);
    if (err.response?.status === 401) {
      const detail = err.response?.data?.detail;
      const msg = requestErrorMessage(err);
      clearStaffSession();
      if (err.config?.url?.includes('/admin/login') || err.config?.url?.includes('/technician/activate')) {
        apiErrorHandler(msg);
        return Promise.reject(err);
      }
      if (isTechnicianEntry()) {
        window.location.replace(getEntryLoginPath(true, window.location.pathname));
      } else {
        window.dispatchEvent(new Event('hxy-admin-session-expired'));
        window.location.hash = '#/login';
      }
      return Promise.reject(err);
    }
    const detail = err.response?.data?.detail;
    const msg = requestErrorMessage(err);
    apiErrorHandler(msg);
    return Promise.reject(err);
  }
);

// Auth
export const login = (username: string, password: string) =>
  client.post<import('./workspaceLogin.ts').StaffLoginResponse>('/admin/login', { username, password });

export const selectStaffWorkspace = (assignmentId: number, selectorToken: string) =>
  client.post<import('./workspaceLogin.ts').WorkspaceSelectResponse>(
    '/admin/workspaces/select',
    { assignment_id: assignmentId },
    { headers: { Authorization: `Bearer ${selectorToken}` } },
  );

export const getTechnicianMe = () => client.get('/technician/me');
export const getMyShifts = (days = 14) => client.get('/technician/my-shifts', { params: { days } });
export const getTechnicianTasks = () => client.get('/technician/tasks');
export const getTechnicianMyTasks = () => client.get<{ items: TechnicianCustomerTask[] }>('/technician/my-tasks');
const customerPath = (id: number, section: string) => `/technician/occupancies/${id}/customer-${section}`;
export const getTechnicianCustomerSummary = (id: number) => client.get<CustomerSummary>(customerPath(id, 'summary'));
export const getTechnicianCustomerHistory = (id: number, page = 1, pageSize = 20) =>
  client.get<Page<CustomerHistoryItem>>(customerPath(id, 'history'), { params: { page, page_size: pageSize } });
export const getTechnicianCustomerReviews = (id: number, page = 1, pageSize = 20) =>
  client.get<Page<CustomerReviewItem>>(customerPath(id, 'reviews'), { params: { page, page_size: pageSize } });
export const getTechnicianCustomerReports = (id: number, page = 1, pageSize = 20) =>
  client.get<Page<CustomerReportItem>>(customerPath(id, 'reports'), { params: { page, page_size: pageSize } });
export const getTechnicianCustomerReport = (id: number, reportId: string) =>
  client.get<CustomerReportDetail>(`${customerPath(id, 'reports')}/${encodeURIComponent(reportId)}`);
export const getTechnicianCustomerTags = (id: number) => client.get<CustomerTags>(customerPath(id, 'tags'));
export const addTechnicianCustomerTag = (id: number, tagId: number, idempotencyKey: string) =>
  client.post<{ id: number; tag_id: number; version: number }>(customerPath(id, 'tags'), { tag_id: tagId, idempotency_key: idempotencyKey });
export const revokeTechnicianCustomerTag = (id: number, contributionId: number, version: number, reason: string) =>
  client.delete<{ id: number; version: number; revoked: true }>(`${customerPath(id, 'tags')}/contributions/${contributionId}`, { data: { expected_version: version, reason } });
export const getTechnicianServiceReference = (occupancyId: number) =>
  client.get<TechnicianServiceReferenceResponse>(`/technician/occupancies/${occupancyId}/service-reference`);
export const getTechnicianServiceReferenceTaxonomy = () => client.get('/technician/service-reference-taxonomy');
export const getTechnicianServiceHistory = (page = 1, pageSize = 20, profileStatus: 'all' | 'confirmed' | 'pending' = 'all', recordStatus: 'all' | 'pending' | 'completed' = 'all') =>
  client.get('/technician/service-history', { params: { page, page_size: pageSize, profile_status: profileStatus, record_status: recordStatus } });
export const getTechnicianServiceOrders = (status: 'in_progress' | 'history' = 'in_progress', page = 1, pageSize = 30) =>
  client.get('/admin/v2/service-orders', { params: { status, page, page_size: pageSize } });
export const createProfileRecord = (customerId: number, data: { tags: string[]; service_note: string }, idempotencyKey?: string) =>
  client.post(`/admin/v2/customers/${customerId}/profile-records`, data, {
    headers: { 'Idempotency-Key': idempotencyKey || (globalThis.crypto?.randomUUID?.() || `legacy-profile-${Date.now()}`) },
  });
export const submitTechnicianLeave = (data: { start_date: string; end_date: string; reason: string }) => client.post('/technician/leave-requests', data);
export const confirmTechnicianService = (occupancyId: number, idempotencyKey: string) => client.post(`/technician/occupancies/${occupancyId}/confirm`, { idempotency_key: idempotencyKey });
export const finishTechnicianService = (occupancyId: number, idempotencyKey: string) => client.post(`/technician/occupancies/${occupancyId}/finish`, { idempotency_key: idempotencyKey });
export const getMembershipVerificationSelections = () => client.get('/technician/membership-verification/selections');
export const scanMembershipCode = (codeToken: string) => client.post('/technician/membership-verification/scan', { code_token: codeToken });
export const consumeMembershipCode = (codeToken: string, selectionSessionId: string) => client.post('/technician/membership-verification/consume', { code_token: codeToken, selection_session_id: selectionSessionId, idempotency_key: `member-verify-${globalThis.crypto?.randomUUID?.() || Date.now()}` });

export const getTodayStats = () => client.get('/admin/stats');
export const getTodayAppointments = () => client.get('/admin/today-appointments');
export const checkIn = (id: number) => client.post(`/admin/orders/${id}/check-in`);
export const complete = (id: number) => client.post(`/admin/orders/${id}/complete`);

// Live store operations. The server owns every state transition.
export const getLiveBoard = () => client.get('/operations/live-board');
export const operationCheckIn = (orderId: number, idempotencyKey: string) =>
  client.post(`/operations/orders/${orderId}/check-in`, { idempotency_key: idempotencyKey });
export const readyService = (serviceOrderId: number, idempotencyKey: string) =>
  client.post(`/operations/service-orders/${serviceOrderId}/ready`, { idempotency_key: idempotencyKey });
export const startService = (serviceOrderId: number, idempotencyKey: string) =>
  client.post(`/operations/service-orders/${serviceOrderId}/start`, { idempotency_key: idempotencyKey });
export const finishService = (serviceOrderId: number, idempotencyKey: string) =>
  client.post(`/operations/service-orders/${serviceOrderId}/finish`, { idempotency_key: idempotencyKey });
export const settleService = (serviceOrderId: number, idempotencyKey: string) =>
  client.post(`/operations/service-orders/${serviceOrderId}/settle`, {
    idempotency_key: idempotencyKey,
    payment_method: 'prepaid',
    received_amount_cents: 0,
    payment_reference: '',
  });

// Orders
export const getOrders = (params?: any) => client.get('/admin/orders', { params });
export const getOrderDetail = (orderId: number) => client.get(`/admin/orders/${orderId}`);
export const getOrderReconciliation = (days = 30) => client.get('/admin/order-reconciliation', { params: { days } });
export const syncOrderReconciliation = (days = 30) => client.post('/admin/order-reconciliation/sync', null, { params: { days } });
export const getOperationalExceptions = (status = 'open') => client.get('/admin/exceptions', { params: { status } });
export const getServiceAnomalies = () => client.get('/admin/v2/service-anomalies');
export const syncServiceAnomalies = () => client.post('/admin/v2/service-anomalies/sync');
export const resolveOperationalException = (id: number, resolution_note: string) => client.post(`/admin/exceptions/${id}/resolve`, { resolution_note });
export const assignOperationalException = (id: number, staff_id?: number) => client.post(`/admin/exceptions/${id}/assign`, { staff_id });
export const acknowledgeOperationalException = (id: number) => client.post(`/admin/exceptions/${id}/acknowledge`);
export const getSelectionSessions = (status?: string, needsPositionAssignment?: boolean, pagination?: { page: number; page_size: number }, activeOnly?: boolean, staleOnly?: boolean, period?: 'all' | 'today' | '7d') =>
  client.get('/admin/v2/selection-sessions', { params: { status, needs_position_assignment: needsPositionAssignment, active_only: activeOnly, stale_only: staleOnly, period, ...pagination } });
export const getSelectionSession = (sessionId: string) => client.get(`/admin/v2/selection-sessions/${sessionId}`);
export const getManagerWorkbench = () => client.get('/admin/v2/manager/workbench');
export const getManagerUnassignedServices = () => client.get('/admin/v2/manager/unassigned-services');
export const managePortion = (session: string, key: string, action: 'confirm' | 'release', version: number) =>
  client.post(`/admin/v2/manager/service-orders/${encodeURIComponent(session)}/portions/${encodeURIComponent(key)}/${action}`, { version });
export const servePortion = (session: string, key: string, action: 'start' | 'finish', version: number) =>
  client.post(`/technician/selections/${encodeURIComponent(session)}/portions/${encodeURIComponent(key)}/${action}`, { version });

export const getManagerServiceOrders = (status: 'waiting_service' | 'in_service' | 'completed') => client.get('/admin/v2/manager/service-orders', { params: { status } });
export const assignSelectionPosition = (sessionId: string, roomId: number) =>
  client.post<PositionOccupancy>(`/admin/v2/selection-sessions/${sessionId}/assign-position`, { room_id: roomId });
export const getCustomerProfileRecords = (userId: number) => client.get(`/admin/v2/users/${userId}/customer-profile-records`);
export const getProjectRecordOptions = (schemaVersion: 6 | 7 = 7) => client.get('/technician/service-record-options', { params: { schema_version: schemaVersion } });
export const getOwnRecordVersions = (id: number, page = 1) => client.get(`/technician/service-records/${id}/versions`, {params:{page}});
export const createCustomerProfileRecord = (data: {
  user_id: number;
  selection_session_id?: string;
  technician_id?: number;
  source?: 'customer_statement' | 'service_observation' | 'both';
  schema_version?: 1 | 2 | 3 | 4 | 5 | 6 | 7;
  taxonomy_version?: 'service_reference_v1' | 'service_reference_v2' | 'service_reference_v3' | 'service_reference_v4' | 'service_record_v1' | 'service_handoff_v1';
  customer_confirmed?: boolean;
  profile: Record<string, unknown>;
  signals: string[];
  note: string;
  correction_of_id?: number;
  correction_reason?: string;
}, idempotencyKey?: string) => client.post('/admin/v2/customer-profile-records', data, {
  headers: { 'Idempotency-Key': idempotencyKey || (globalThis.crypto?.randomUUID?.() || `profile-${Date.now()}-${Math.random().toString(36).slice(2)}`) },
});
export const confirmSelectionSession = (id: string) => client.post(`/admin/v2/selection-sessions/${id}/confirm`);
export const cancelSelectionSession = (id: string) => client.post(`/admin/v2/selection-sessions/${id}/cancel`);
export const redeemAnnualGift = (sessionId: string, data: { cycle_id: string; service_line_id: string; idempotency_key: string }) =>
  client.post(`/admin/v2/selection-sessions/${sessionId}/annual-gift/redeem`, data);
export const cancelSelectionServiceLine = (sessionId: string, serviceLineId: string, reason: string) =>
  client.post(`/admin/v2/selection-sessions/${sessionId}/service-lines/${serviceLineId}/cancel`, { reason });
export const getSelectionChangeRequests = (state = 'awaiting_staff_confirmation') =>
  client.get('/admin/v2/selection-change-requests', { params: { state } });
export const approveSelectionChangeRequest = (id: string) =>
  client.post(`/admin/v2/selection-change-requests/${id}/approve`);
export const rejectSelectionChangeRequest = (id: string, reason: string) =>
  client.post(`/admin/v2/selection-change-requests/${id}/reject`, { reason });
export const settleSelectionSession = (
  id: string,
  data: {
    idempotency_key: string;
    payment_method: string;
    received_amount_cents: number;
    payment_reference: string;
    reason?: string;
    service_adjustment_cents?: number;
    adjustment_reason_code?: string;
    responsibility?: string;
  },
) => client.post(`/operations/selection-sessions/${id}/settle`, data);
export const registerRefundNote = (
  orderId: number,
  data: {
    idempotency_key: string;
    amount_cents: number;
    reason_code: string;
    responsibility: string;
    refund_reference: string;
    reason: string;
  },
) => client.post(`/operations/orders/${orderId}/refund-note`, data);

// 顾客到店 DIY 选单，不创建订单、不涉及支付。
export const getLiveServicePositionMap = () =>
  client.get<LiveServicePositionMap>('/admin/live-service-position-map');
export const createKioskSession = (roomId: number, deviceLabel = '共享 iPad') =>
  client.post('/admin/kiosk-sessions', { room_id: roomId, device_label: deviceLabel });
export type PositionQr = {
  qr_id: number;
  store_id: number;
  room_id: number;
  position_code: string;
  position_name: string;
  source: string;
  status: 'active' | 'disabled';
  token: string;
  url: string;
  last_accessed_at: string | null;
  created_at: string | null;
};
export const getDoorPrintSheet = () => client.get<{
  store_name: string; items: { code: string; name: string; type: 'sofa' | 'room'; shared_room?: boolean; url: string | null }[];
}>('/admin/service-positions/door-print-sheet');
export const getPositionQrLink = (roomId: number) =>
  client.get<PositionQr>(`/admin/service-positions/${roomId}/qr-link`);
export const updateServicePositionOperationalStatus = (roomId: number, operationalStatus: 'active' | 'inactive', reason: string) =>
  client.patch(`/admin/service-positions/${roomId}/operational-status`, { operational_status: operationalStatus, reason });
export type ServicePositionConfiguration = {
  maintenance_note: string;
  display_order: number;
};
export type ServicePositionConfigurationResult = ServicePositionConfiguration & { id: number };
export const updateServicePositionConfiguration = (roomId: number, payload: ServicePositionConfiguration) =>
  client.patch<ServicePositionConfigurationResult>(`/admin/service-positions/${roomId}/configuration`, payload);
export const updatePositionQr = (qrId: number, status: 'active' | 'disabled', reason: string) =>
  client.patch<PositionQr>(`/admin/service-position-qrs/${qrId}`, { status, reason });
export const regeneratePositionQr = (qrId: number, reason = '重新生成现场二维码') =>
  client.post<PositionQr>(`/admin/service-position-qrs/${qrId}/regenerate`, { reason });
export const rebindPositionQr = (qrId: number, targetRoomId: number, reason: string) =>
  client.post<PositionQr>(`/admin/service-position-qrs/${qrId}/rebind`, { target_room_id: targetRoomId, reason });
export const startPositionService = (occupancyId: number, expectedMinutes = 60) =>
  client.post<PositionOccupancy>(`/admin/occupancies/${occupancyId}/start-service`, { expected_minutes: expectedMinutes });
export const finishPositionService = (occupancyId: number) =>
  client.post<PositionOccupancy>(`/admin/occupancies/${occupancyId}/finish-service`, {});

// Analytics
export const getAnalytics = (days = 7) => client.get('/admin/analytics', { params: { days } });
export const getOperatingReview = (signal: AbortSignal) =>
  client.get('/admin/v2/brand/operating-review', { signal });
export const getBrandOverview = (startDate: string, endDate: string) =>
  client.get('/admin/v2/brand/overview', { params: { start_date: startDate, end_date: endDate } });
export const getBrandExceptions = (status = 'open') =>
  client.get('/admin/v2/brand/exceptions', { params: { status } });
export const getBrandWorkforce = (day?: string) =>
  client.get('/admin/v2/brand/workforce', { params: { day } });
export const getOperationsSummary = (startDate: string, endDate: string, compare = true) =>
  client.get('/admin/operations-summary', { params: { start_date: startDate, end_date: endDate, compare } });
export type ServiceReferenceSummary = {
  total: number;
  confirmed: number;
  confirmation_rate_percent: number;
  corrected: number;
  correction_rate_percent: number;
};
export const getServiceReferenceSummary = () =>
  client.get<ServiceReferenceSummary>('/admin/v2/service-reference-summary');
export const getAuditLogs = (params: Record<string, string | number | undefined>) =>
  client.get('/admin/audit-logs', { params });
export const exportAuditLogs = (params: Record<string, string | number | undefined>) =>
  client.get('/admin/audit-logs', { params: { ...params, export: true }, responseType: 'blob' });
export const getFeedback = (params?: Record<string, string | number | boolean | undefined>) =>
  client.get('/admin/v2/feedback', { params });
export const getFeedbackDetail = (type: 'service_review' | 'visit_feedback', id: number) =>
  client.get(`/admin/v2/feedback/${type}/${id}`);
export const updateFeedbackFollowUp = (type: 'service_review' | 'visit_feedback', id: number, data: { follow_up_status: string; follow_up_note: string }) =>
  client.patch(`/admin/v2/feedback/${type}/${id}`, data);

// Coupons
export const getCoupons = (storeId?: number) => client.get('/admin/coupons', { params: { store_id: storeId } });
export const createCoupon = (data: any, storeId?: number) => client.post('/admin/coupons', data, { params: { store_id: storeId } });
export const updateCoupon = (id: number, data: any, storeId?: number) =>
  client.post(`/admin/coupons/${id}`, data, { params: { store_id: storeId } });
export const toggleCouponStatus = (id: number, status: string, storeId?: number) =>
  updateCoupon(id, { status, request_id: crypto.randomUUID() }, storeId);
export const getMemberSyncReceipts = (storeId?: number) =>
  client.get('/admin/v2/member-sync/receipts', { params: { store_id: storeId } });
export const getMembershipOverview = (storeId?: number) =>
  client.get('/admin/v2/membership/overview', { params: { store_id: storeId } });
export const getLearningGovernance = (storeId?: number, days = 30) =>
  client.get('/admin/v2/learning/overview', { params: { store_id: storeId, days } });
export const getCouponOverview = (storeId?: number, days = 30, startDate?: string, endDate?: string) =>
  client.get('/admin/v2/coupons/overview', { params: { store_id: storeId, days, start_date: startDate, end_date: endDate } });
export const getCouponLedger = (params: { store_id?: number; template_id?: number; status?: string; page?: number; page_size?: number } = {}) =>
  client.get('/admin/v2/coupons/ledger', { params });
export const getCouponPosters = (params: { store_id?: number; template_id?: number; claimed?: boolean; page?: number; page_size?: number } = {}) =>
  client.get('/admin/v2/coupons/posters', { params });
export const getCouponPosterLink = (posterId: number, storeId?: number) =>
  client.get(`/admin/v2/coupons/posters/${posterId}/link`, { params: { store_id: storeId } });
export const getCouponRedemptionEvents = (params: { store_id?: number; template_id?: number; days?: number; page?: number; page_size?: number } = {}) =>
  client.get('/admin/v2/coupons/redemptions', { params });
export const exportCouponRecords = (params: { dataset: 'ledger' | 'redemptions'; store_id?: number; template_id?: number; status?: string; days?: number }) =>
  client.get('/admin/v2/coupons/export', { params, responseType: 'blob' });
export const issueCouponToCustomer = (templateId: number, userId: number, storeId?: number) =>
  client.post(`/admin/v2/coupons/${templateId}/issue`, { user_id: userId }, { params: { store_id: storeId } });
export const getCouponRedemptions = (templateId: number, status?: string, storeId?: number, page = 1, pageSize = 50) =>
  client.get(`/admin/v2/coupons/${templateId}/redemptions`, { params: { status, store_id: storeId, page, page_size: pageSize } });

// Rooms
export const getStoreMasterData = (params?: any) => client.get('/admin/v2/stores', { params });
export const createStoreMasterData = (data: any) => client.post('/admin/v2/stores', data);
export const updateStoreMasterData = (id: number, data: any) => client.patch(`/admin/v2/stores/${id}`, data);
export const getStoreOpeningCheck = (id: number) => client.get(`/admin/v2/stores/${id}/opening-check`);
export const getRooms = (params?: any) => client.get('/admin/v2/rooms', { params });
export const createRoom = (data: any) => client.post('/admin/v2/rooms', data);
export const deleteRoom = (id: number) => client.delete(`/admin/v2/rooms/${id}`);
export const getRoomStats = () => client.get('/admin/v2/rooms/stats');
export const operateRoom = (id: number, data: { action: string; technician_id?: number; note?: string }) =>
  client.post(`/admin/v2/rooms/${id}/operate`, data);

// Technicians
export const getTechnicians = (params?: any) => client.get('/admin/v2/technicians', { params });
export const createTechnician = (data: any) => client.post('/admin/v2/technicians', data);

const lifecycleIdempotencyKey = (action: string, id: number) => {
  const random = typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
  return `${action}:${id}:${random}`.slice(0, 128);
};

const lifecycleRequestConfig = (action: string, id: number, idempotencyKey?: string) => ({
  headers: { 'Idempotency-Key': idempotencyKey || lifecycleIdempotencyKey(action, id) },
});

export const inviteTechnician = (id: number, idempotencyKey?: string) =>
  client.post(`/admin/v2/technicians/${id}/invite`, undefined, lifecycleRequestConfig('invite', id, idempotencyKey));
export const activateTechnician = (token: string, password: string) =>
  client.post('/technician/activate', { token, password });
export const resetTechnicianLogin = (id: number, idempotencyKey?: string) =>
  client.post(`/admin/v2/technicians/${id}/reset-login`, undefined, lifecycleRequestConfig('reset-login', id, idempotencyKey));
export const disableTechnicianLogin = (id: number, idempotencyKey?: string) =>
  client.post(`/admin/v2/technicians/${id}/disable`, undefined, lifecycleRequestConfig('disable', id, idempotencyKey));
export const restoreTechnicianLogin = (id: number, idempotencyKey?: string) =>
  client.post(`/admin/v2/technicians/${id}/restore`, undefined, lifecycleRequestConfig('restore', id, idempotencyKey));
export const rehireTechnician = (id: number, idempotencyKey?: string) =>
  client.post(`/admin/v2/technicians/${id}/rehire`, undefined, lifecycleRequestConfig('rehire', id, idempotencyKey));
export const resignTechnician = (id: number, reason: string, idempotencyKey?: string) =>
  client.post(`/admin/v2/technicians/${id}/resign`, { reason }, lifecycleRequestConfig('resign', id, idempotencyKey));
export const getTechnicianLeaveRequests = (status?: string) => client.get('/admin/v2/technician-leave-requests', { params: { status } });
export const getTechnicianBoard = (day?: string) => client.get('/admin/v2/technician-board', { params: { day } });
export const getTechnicianShifts = (start_date: string, end_date: string) => client.get('/admin/v2/technician-shifts', { params: { start_date, end_date } });
export const getTechnicianHours = (start_date: string, end_date: string) => client.get('/admin/v2/technician-hours', { params: { start_date, end_date } });
export const saveTechnicianShift = (data: any) => client.put('/admin/v2/technician-shifts', data);
export const copyTechnicianShiftWeek = (data: any) => client.post('/admin/v2/technician-shifts/copy-week', data);
export const approveTechnicianLeave = (id: number, review_note = '') => client.post(`/admin/v2/technician-leave-requests/${id}/approve`, { review_note });
export const rejectTechnicianLeave = (id: number, review_note: string) => client.post(`/admin/v2/technician-leave-requests/${id}/reject`, { review_note });

// Projects
export const getProjectsAdmin = (storeId?: number) => client.get('/admin/v2/projects', { params: storeId ? { store_id: storeId } : undefined });
export const createProject = (data: any) => client.post('/admin/v2/projects', data);
export const updateProject = (id: number, data: any) => client.post(`/admin/v2/projects/${id}`, data);
export const getAddonsAdmin = (params?: any) => client.get('/admin/v2/addons', { params });
export const createAddon = (data: any) => client.post('/admin/v2/addons', data);
export const updateAddon = (id: number, data: any) => client.post(`/admin/v2/addons/${id}`, data);

export const uploadMedia = (file: File, purpose = 'general', storeId?: number) => {
  const form = new FormData();
  form.append('file', file);
  form.append('purpose', purpose);
  if (storeId !== undefined) form.append('store_id', String(storeId));
  return client.post('/admin/media', form, { headers: { 'Content-Type': 'multipart/form-data' } });
};
export type DirectMediaUploadGrant = {
  upload_token: string;
  key: string;
  ticket: string;
};
export const createDirectMediaUpload = (file: File, purpose = 'general', storeId?: number) =>
  client.post<DirectMediaUploadGrant>('/admin/media/direct-upload', {
    filename: file.name,
    content_type: file.type,
    size_bytes: file.size,
    purpose,
    store_id: storeId,
  });
export const completeDirectMediaUpload = (ticket: string) =>
  client.post('/admin/media/direct-upload/complete', { ticket });
export const isDirectMediaUploadUnavailable = (error: unknown) =>
  axios.isAxiosError(error) && error.response?.data?.detail?.code === 'DIRECT_UPLOAD_UNAVAILABLE';
export const deleteMedia = (id: number) => client.delete(`/admin/media/${id}`);

// Project catalog options
export const ensureCatalogDraft = (projectId: number) => client.post(`/admin/v2/projects/${projectId}/catalog-draft`);
export const getOptionGroups = (projectId: number) => client.get(`/admin/v2/projects/${projectId}/option-groups`);
export const createOptionGroup = (projectId: number, data: any) => client.post(`/admin/v2/projects/${projectId}/option-groups`, data);
export const updateOptionGroup = (projectId: number, groupId: number, data: any) => client.patch(`/admin/v2/projects/${projectId}/option-groups/${groupId}`, data);
export const deleteOptionGroup = (projectId: number, groupId: number) => client.delete(`/admin/v2/projects/${projectId}/option-groups/${groupId}`);
export const createOptionChoice = (projectId: number, groupId: number, data: any) => client.post(`/admin/v2/projects/${projectId}/option-groups/${groupId}/choices`, data);
export const updateOptionChoice = (projectId: number, groupId: number, choiceId: number, data: any) => client.patch(`/admin/v2/projects/${projectId}/option-groups/${groupId}/choices/${choiceId}`, data);
export const deleteOptionChoice = (projectId: number, groupId: number, choiceId: number) => client.delete(`/admin/v2/projects/${projectId}/option-groups/${groupId}/choices/${choiceId}`);
export const copyOptionGroups = (projectId: number, sourceProjectId: number) => client.post(`/admin/v2/projects/${projectId}/option-groups/copy-from/${sourceProjectId}`);
export const validateCatalogPublication = (projectId: number) => client.get(`/admin/v2/projects/${projectId}/validate-publication`);
export const publishCatalog = (projectId: number) => client.post(`/admin/v2/projects/${projectId}/publish`);
export const getCatalogVersions = (projectId: number) => client.get(`/admin/v2/projects/${projectId}/versions`);
export const previewCatalogPrice = (projectId: number, data: { choice_ids: number[]; is_member: boolean; confirmed_at: string; store_timezone: string }) => client.post(`/admin/v2/projects/${projectId}/price-preview`, data);

export const getPageContent = (pageKey = 'diy-home', storeId?: number) => client.get('/admin/v2/page-content', { params: { page_key: pageKey, store_id: storeId } });
export const updatePageContent = (pageKey: string, data: any, storeId?: number) => client.put('/admin/v2/page-content', data, { params: { page_key: pageKey, store_id: storeId } });
export const getPageContentVersions = (pageKey = 'diy-home', storeId?: number) => client.get('/admin/v2/page-content/versions', { params: { page_key: pageKey, store_id: storeId } });
export const rollbackPageContent = (versionId: number, pageKey = 'diy-home', storeId?: number) => client.post(`/admin/v2/page-content/versions/${versionId}/rollback`, {}, { params: { page_key: pageKey, store_id: storeId } });

// Products
export const getProductsAdmin = () => client.get('/admin/v2/products');
export const createProduct = (data: any) => client.post('/admin/v2/products', data);

// Tags
export const getTags = () => client.get('/admin/v2/tags');
export const createTag = (data: any) => client.post('/admin/v2/tags', data);
export const deleteTag = (id: number) => client.delete(`/admin/v2/tags/${id}`);

// Users
export const getUsers = (params?: any) => client.get('/admin/v2/users', { params });
export const exportCustomers = (params?: any) => client.get('/admin/v2/customers/export', { params, responseType: 'blob' });
export const getCustomerExports = () => client.get('/admin/v2/customer-exports');
export const getMembershipEntitlements = (userId: number, storeId?: number) => client.get<MembershipExplanation>(`/admin/v2/users/${userId}/membership-entitlements`, { params: { store_id: storeId } });
export const getCustomerTrustedDevice = (userId: number) => client.get(`/admin/v2/users/${userId}/trusted-device`);
export const getCustomerPhone = (userId: number) => client.get(`/admin/v2/users/${userId}/phone`);
export const revokeCustomerTrustedDevice = (userId: number, reason: string) => client.post(`/admin/v2/users/${userId}/trusted-device/revoke`, { reason });
export const addUserTag = (userId: number, tagId: number) =>
  client.post(`/admin/v2/users/${userId}/tags`, { tag_id: tagId });
export type MembershipPaymentPayload = {
  payment_channel: string;
  payment_reference: string;
  rights_confirmed: boolean;
};
export const enrollAnnualMembership = (userId: number, data: MembershipPaymentPayload) =>
  client.post(`/admin/v2/users/${userId}/membership/enroll`, data);
export const renewAnnualMembership = (userId: number, data: MembershipPaymentPayload) =>
  client.post(`/admin/v2/users/${userId}/membership/renew`, data);
export const cancelAnnualMembership = (userId: number, data: { cycle_id: string; reason: string; refund_disposition: string }) =>
  client.post(`/admin/v2/users/${userId}/membership/cancel`, data);
export const recoverAnnualMembership = (userId: number, data: { cycle_id: string; reason: string; idempotency_key: string }) =>
  client.post(`/admin/v2/users/${userId}/membership/recover`, data);

// Segments
export const getSegments = () => client.get('/admin/v2/segments');
export const createSegment = (data: any) => client.post('/admin/v2/segments', data);
export const recountSegment = (id: number) => client.post(`/admin/v2/segments/${id}/recount`);

// Automations
export const getAutomations = (storeId?: number) => client.get('/admin/v2/automations', { params: { store_id: storeId } });
export const createAutomation = (data: any, storeId?: number) => client.post('/admin/v2/automations', data, { params: { store_id: storeId } });
export const updateAutomation = (id: number, data: any, storeId?: number) => client.post(`/admin/v2/automations/${id}`, data, { params: { store_id: storeId } });
export const deleteAutomationRule = (id: number, storeId?: number) => client.delete(`/admin/v2/automations/${id}`, { params: { store_id: storeId } });
export const getAutomationLogs = (id: number, storeId?: number, page = 1, pageSize = 20) =>
  client.get(`/admin/v2/automations/${id}/logs`, { params: { store_id: storeId, page, page_size: pageSize } });

export { getToken, getStaff };
export const issueHalfPriceCoupon = (userId: number) => client.post('/admin/v2/manager/coupons/half-price/issue', { user_id: userId });
export const validateManagerCoupon = (token: string) => client.post('/admin/v2/manager/coupons/validate', { token });
export const redeemManagerCoupon = (token: string, requestId: string, holderPresent = false, scopeConfirmed = false) => client.post('/admin/v2/manager/coupons/redeem', { token, request_id: requestId, holder_present: holderPresent, scope_confirmed: scopeConfirmed });
export const issueHalfPriceCouponByPhone = (phone: string, name?: string) => client.post('/admin/v2/manager/coupons/half-price/issue-by-phone', { phone, name: name || undefined });
export const createHalfPriceCouponLink = (requestId: string) => client.post('/admin/v2/manager/coupons/half-price/poster-link', { request_id: requestId });

export type ManagerCouponHistoryKind = 'issued' | 'redeemed';
export type ManagerCouponHistoryStatus = 'unused' | 'locked' | 'used' | 'expired';
export type ManagerCouponHistoryItem = {
  id: string;
  kind: ManagerCouponHistoryKind;
  at: string;
  coupon_id: number;
  customer_name: string;
  phone_masked: string;
  status: ManagerCouponHistoryStatus;
  source: 'link' | 'direct';
  actor_name?: string | null;
  template_name: string;
};
export type ManagerCouponHistorySummary = {
  issued: number;
  redeemed: number;
  unused: number;
  locked: number;
  expired: number;
};
export const getManagerCouponHistory = (params: { days?: number; kind?: 'all' | ManagerCouponHistoryKind; limit?: number; offset?: number } = {}) =>
  client.get<{ summary: ManagerCouponHistorySummary; items: ManagerCouponHistoryItem[]; next_offset: number | null }>(
    '/admin/v2/manager/coupons/history',
    { params: { days: params.days ?? 30, kind: params.kind ?? 'all', limit: params.limit ?? 30, offset: params.offset ?? 0 } },
  );

export const getManagerDaily = (date?: string) => client.get('/admin/v2/manager/daily', { params: { read_only: true, date } });
export type InspectionVerdict = 'pass' | 'fix' | 'retake';
export type InspectionReview = {
  state: 'pending' | 'running' | 'done' | 'failed' | 'superseded'; attempt: number;
  result: { verdict: InspectionVerdict; location: string; evidence: string; action: string } | null;
  manual_verdict: InspectionVerdict | null; retry_scheduled?: boolean;
};
export type InspectionIssue = {
  id: number; business_date: string; area: string; label: string; slot?: number;
  status: 'fix' | 'retake' | 'reviewing' | 'unreviewed' | 'closed';
  expected_review_id: number; original: NonNullable<InspectionReview['result']>;
  original_media: { url: string } | null; last_media: { url: string } | null;
  last_review: InspectionReview; followup_count: number;
};
export type InspectionPhoto = {
  id: number; slot: number; media_id: number; media?: { url: string } | null;
  reviewable?: boolean; review?: InspectionReview | null; issue?: InspectionIssue | null;
};
export type InspectionArea = { key: string; label: string; group?: 'spa_rooms'; done: boolean; photos?: InspectionPhoto[]; photo?: InspectionPhoto | null };
export const uploadInspectionCapture = (frame: Blob, area: string, businessDate: string, issueId?: number) => {
  const form = new FormData();
  form.append('file', frame, 'inspection.jpg');
  form.append('area', area);
  form.append('business_date', businessDate);
  if (issueId !== undefined) form.append('issue_id', String(issueId));
  return client.post<{ media_id: number; capture_receipt: string }>('/admin/v2/manager/daily/camera-captures', form);
};
export const saveInspectionFollowup = (issue: InspectionIssue, frame: { media_id: number; capture_receipt: string }) =>
  client.post(`/admin/v2/manager/daily/issues/${issue.id}/followups`, { ...frame, expected_review_id: issue.expected_review_id });
type InspectionPhotoInput = { area: string; media_id: number; capture_receipt: string; note?: string; business_date?: string } & (
  | { mode?: 'cover' | 'append' }
  | { mode: 'replace'; photo_id: number; expected_media_id: number }
);
export const saveManagerAreaPhoto = (payload: InspectionPhotoInput) => client.post('/admin/v2/manager/daily/photos', payload);
export const saveManagerMeeting = (payload: { media_id: number; duration_seconds: number; title?: string; attendees?: string }) => client.post('/admin/v2/manager/daily/meeting', payload);
export const submitManagerDaily = () => client.post('/admin/v2/manager/daily/submit');
export const getManagerDailyHistory = (days = 14) => client.get('/admin/v2/manager/daily/history', { params: { days } });
export const getManagerTeam = () => client.get('/admin/v2/manager/daily/team');
export const confirmManagerAssessment = (staffId: number, payload: { course_name: string; kind: string; result: string; note?: string; assignment_id?: string }) => client.post(`/admin/v2/manager/daily/team/${staffId}/assessments`, payload);
export const retryManagerMeetingTranscription = (meetingId: number) => client.post(`/admin/v2/manager/daily/meetings/${meetingId}/retry-transcribe`);
export const getHqAssessments = (status = 'pending') => client.get('/admin/v2/headquarters/assessments', { params: { status } });
export const spotCheckHqAssessment = (id: number, payload: { hq_status: 'passed' | 'returned'; note?: string }) => client.post(`/admin/v2/headquarters/assessments/${id}/spot-check`, payload);
