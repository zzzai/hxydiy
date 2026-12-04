from app.models.core import AuditLog, EventLog, Staff, Store, User
from app.models.member_followup import MemberFollowupTask, MemberFollowupEvent, MemberFollowupDelivery
from app.models.personal_training import TrainingObservation, PersonalTrainingGoal, TrainingNotification
from app.models.technician_service_feedback import TechnicianServiceGrant, TechnicianServiceNote, TechnicianServiceHandoff
from app.models.catalog import Addon, PriceBook, Product, Project
from app.models.marketing import CouponTemplate, MemberPlan, Recharge, UserCoupon
from app.models.orders import Cart, Order, OrderEvent
from app.models.operations import Room, Technician
from app.models.room_assign import RoomAssignment
from app.models.service import ServiceAssignment, ServiceOrder, StateTransition, Visit
from app.models.selection import SelectionChangeRequest, SelectionRevision, SelectionSession, ServiceLine
from app.models.occupancy import PositionOccupancy
from app.models.scrm import AutomationLog, AutomationRule, CustomerSegment, CustomerTag, CustomerTagRelation
from app.models.identity import CustomerVerificationCode
from app.models.content import PageContent, PageContentVersion
from app.models.browser import BrowserInstance
from app.models.feedback import ServiceFeedback, VisitFeedback
from app.models.external_identity import CustomerExternalIdentity
from app.models.membership import MembershipBenefitGrant, MembershipCard
from app.models.membership_verification import CustomerTrustedDevice, MembershipCode
from app.models.settlement import SettlementAdjustment
from app.models.service_position_qr import ServicePositionQr
from app.models.customer_profile import CustomerProfileRecord
from app.models.customer_profile_state import CustomerProfileConsent, CustomerProfileCurrent
from app.models.technician_portal import TechnicianInvite, TechnicianLeaveRequest, TechnicianShift
from app.models.media import MediaAsset
from app.models.staff_access import StaffScopeAssignment
from app.models.staff_external_identity import StaffExternalIdentity, StaffOAuthAttempt
from app.models.customer_tag_contribution import CustomerTagContribution
from app.models.exception_queue import OperationalException
from app.models.catalog_options import (
    CHARGE_MODES,
    CHOICE_TYPES,
    OptionChoicePrice,
    ProjectCatalogVersion,
    ProjectOptionChoice,
    ProjectOptionGroup,
)


__all__ = [
    "Addon", "AuditLog", "Cart", "CouponTemplate", "MemberPlan", "Order",
    "OrderEvent", "EventLog", "PriceBook", "Product", "Project", "Recharge", "Staff", "Store",
    "User", "UserCoupon",    "AutomationLog", "AutomationRule", "CustomerSegment", "CustomerTag",
    "CustomerTagRelation", "Room", "RoomAssignment", "ServiceAssignment", "ServiceOrder",
    "StateTransition", "Technician", "Visit", "SelectionSession", "SelectionRevision", "SelectionChangeRequest", "ServiceLine", "PositionOccupancy",
    "CustomerVerificationCode", "PageContent", "PageContentVersion", "BrowserInstance", "ServiceFeedback", "VisitFeedback", "CustomerExternalIdentity",
    "MembershipBenefitGrant", "MembershipCard", "CustomerTrustedDevice", "MembershipCode", "SettlementAdjustment", "ServicePositionQr",
    "CustomerProfileRecord", "CustomerProfileConsent", "CustomerProfileCurrent",
    "TechnicianInvite", "TechnicianLeaveRequest", "TechnicianShift",
    "MediaAsset",
    "StaffScopeAssignment",
    "StaffExternalIdentity", "StaffOAuthAttempt", "CustomerTagContribution",
    "OperationalException",
    "MemberFollowupTask", "MemberFollowupEvent", "MemberFollowupDelivery",
    "TrainingObservation", "PersonalTrainingGoal", "TrainingNotification",
    "TechnicianServiceGrant", "TechnicianServiceNote", "TechnicianServiceHandoff",
    "CHARGE_MODES", "CHOICE_TYPES", "OptionChoicePrice", "ProjectCatalogVersion",
    "ProjectOptionChoice", "ProjectOptionGroup",
]

from app.models.staff_learning import LearningCourseVersion, StaffLearningAssignment, StaffLearningEvent

from app.models.learning_cycle import LearningActivitySpan, LearningPracticeEvent
__all__.extend(["LearningActivitySpan", "LearningPracticeEvent"])

from app.models.inspection import InspectionDelivery, InspectionFollowup
from app.models.daily_ops import DailyAreaPhoto, DailyAreaPhotoReview, DailyMeetingRecording, DailyStoreCheckin, TrainingAssessment

__all__.extend([
    "DailyAreaPhoto", "DailyAreaPhotoReview", "InspectionDelivery", "InspectionFollowup",
    "DailyMeetingRecording",
    "DailyStoreCheckin",
    "TrainingAssessment",
])

from app.models.coupon_poster import CouponPosterLink
__all__.append("CouponPosterLink")
from app.models.member_consumption import (
    MembershipBalanceSnapshot,
    MembershipConsumptionBatch,
    MembershipConsumptionBill,
    MembershipConsumptionLine,
)
__all__.extend([
    "MembershipBalanceSnapshot",
    "MembershipConsumptionBatch",
    "MembershipConsumptionBill",
    "MembershipConsumptionLine",
])

from app.models.meeting_session import DailyMeetingPart, DailyMeetingSession
__all__.extend(["DailyMeetingPart", "DailyMeetingSession"])

from app.models.store_inventory import StoreStockEvent, StoreStockRule, StoreTrafficDay
from app.models.manager_purchase import ManagerPurchaseRequest
from app.models.store_return import StoreReturnEvent
__all__.extend(["StoreStockEvent", "StoreStockRule", "StoreTrafficDay", "ManagerPurchaseRequest"])
