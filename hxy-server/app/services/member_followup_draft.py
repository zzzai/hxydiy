"""Prepare a private staff draft on demand from approved, categorical service evidence."""

from datetime import timedelta
import hashlib
import json

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.models.member_followup import MemberFollowupEvent as Event
from app.models.technician_service_feedback import TechnicianServiceHandoff as Handoff
from app.services import member_followups as follow
from app.services.learning_ai import LearningAIError, LearningAIProvider


POLICY_VERSION = "followup-opening-v1"
NEUTRAL = {"source": "neutral", "opening": "您好，我们按上次的约定来回访。", "question": "那次服务之后您感觉怎么样？"}
PREFERENCES = {
    "quiet": ("communication", "下次先问是否想安静"),
    "chat": ("communication", "下次先问是否想聊天"),
    "lighter": ("pressure", "下次从较轻力度开始确认"),
    "warmer": ("temperature", "下次先确认是否想暖一点"),
    "cooler": ("temperature", "下次先确认是否想凉一点"),
}
# Generated prose can combine these words. Statements about treatment, replies,
# purchases, an actual adjustment, names and numbers are outside this vocabulary.
COMMON_WORDS = (
    "您好", "你好", "上次", "那次", "这次", "下次", "您", "我们", "我", "约好了", "约好", "按约", "约定",
    "联系", "回访", "一下", "想", "再", "来", "就", "跟", "和", "向", "聊聊", "聊", "问问", "问", "了解一下", "了解",
    "服务", "时", "当时", "之前", "以后", "之后", "开始", "前", "先", "现在", "方便", "这会儿", "简单",
    "的", "对", "关于", "说说", "说", "听听", "感受", "感觉", "觉得", "怎么样", "如何", "是否", "合适",
    "希望", "确认", "哪种", "怎样", "更", "些", "吗", "呢", "，", "。", "？",
)
TOPIC_WORDS = {"pressure": ("力度", "轻重"), "temperature": ("温度", "水温"), "communication": ("沟通方式", "沟通", "交流方式", "交流")}
PREFERENCE_WORDS = {"quiet": ("安静",), "chat": ("聊天",), "lighter": ("轻一点", "较轻", "轻"),
                    "warmer": ("暖一点", "暖"), "cooler": ("凉一点", "凉")}


def provider():
    return LearningAIProvider() if settings.learning_ai_ready else None


def evidence_for(db, task):
    label = db.scalar(select(Event.note).where(Event.task_id == task.id, Event.kind == "created"))
    explicit = next((code for code, value in follow.TOPICS.items() if value == label), None)
    rows = db.scalars(select(Handoff).where(Handoff.store_id == task.store_id, Handoff.customer_id == task.customer_id,
                      Handoff.grant_id == task.grant_id, Handoff.confirmed_at <= follow.now(), Handoff.expires_at > follow.now())
                      .order_by(Handoff.confirmed_at.desc(), Handoff.id.desc()))
    for row in rows:
        if row.value not in PREFERENCES:
            continue
        topic, _ = PREFERENCES[row.value]
        if explicit == topic or (not explicit and any(word in task.reason for word in follow.OPENING_TOPICS[row.value])):
            return topic, row.value, [row.id, follow.utc(row.confirmed_at).isoformat(), follow.utc(row.expires_at).isoformat()]
    return explicit, None, []


def allowed_words(text, words):
    if not isinstance(text, str) or not 5 <= len(text) <= 64:
        return False
    ends = {0}
    for start in range(len(text)):
        if start in ends:
            ends.update(start + len(w) for w in words if text.startswith(w, start))
    return len(text) in ends


def safe_draft(reply, topic, preference):
    data = json.loads(reply.content)
    if not isinstance(data, dict) or set(data) != {"opening", "question"}:
        return NEUTRAL
    words = COMMON_WORDS + TOPIC_WORDS[topic] + PREFERENCE_WORDS.get(preference, ())
    opening, question = data["opening"], data["question"]
    greeting_words = ("您好", "你好", "上次", "那次", "这次", "您", "我们", "约好", "约好了", "按约", "约定",
                      "联系", "回访", "一下", "想", "再", "来", "就", "跟", "和", "向", "聊聊", "聊", "问问", "问", "了解一下",
                      "服务", "时", "的", "关于", "，", "。") + TOPIC_WORDS[topic]
    if not allowed_words(opening, greeting_words) or not allowed_words(question, words):
        return NEUTRAL
    if (not opening.startswith(("您好", "你好")) or not opening.endswith("。") or "？" in opening
            or not question.startswith(("您觉得", "您感觉", "您希望", "您方便", "您对", "您现在"))
            or question.count("？") != 1 or not question.endswith("？") or "。" in question or "，" in question
            or not any(w in question for w in TOPIC_WORDS[topic] + PREFERENCE_WORDS.get(preference, ()))):
        return NEUTRAL
    return {"source": "ai", "opening": opening, "question": question}


def generate(ai, topic, preference):
    facts = {"回访主题": follow.TOPICS[topic]}
    if preference:
        facts["顾客已确认的下次服务要点"] = PREFERENCES[preference][1]
    messages = [
        {"role": "system", "content":
         "为一次顾客已同意的服务回访写短短两句，返回 JSON 对象，字段 opening 和 question。"
         "代表门店用我们或无主语。开场以您好开头并以句号结束，只说明按约联系这个主题。"
         "另写一句以您觉得、您感觉或您希望开头的单句，只问给出的主题，不加逗号，以一个问号结束。"
         "可用「上次约好」「聊聊」「您觉得」「合适吗」「感受怎么样」等自然短语。"
         "有下次服务要点才可就该要点提问。不得声称已调整、已有回复、已有改善，不写姓名、号码、疗效、营销。"},
        {"role": "user", "content": json.dumps(facts, ensure_ascii=False)},
    ]
    try:
        return safe_draft(ai.chat(messages, response_format={"type": "json_object"}), topic, preference)
    except (LearningAIError, ValueError, KeyError, TypeError):
        return NEUTRAL


def inspect_source(db, actor, task_id, expected_version):
    task = follow.lock_task(db, task_id, actor.store_id)
    if not task:
        follow.missing()
    follow.check_actor(db, actor, lock=True)
    grant = follow.reconcile(db, task)
    if task.owner_staff_id != actor.id or task.owner_role != actor.role:
        follow.missing()
    if not grant or task.status not in follow.OPEN or task.version != expected_version:
        follow.fail(409, "FOLLOWUP_DRAFT_UNAVAILABLE", "回访或授权已变化，请重新打开核对")
    topic, preference, evidence_version = evidence_for(db, task)
    source = [POLICY_VERSION, settings.learning_ai_model, task.store_id, task.grant_id, task.customer_id,
              task.id, task.version, task.channel, follow.utc(grant.customer_confirmed_at).isoformat(),
              follow.utc(grant.followup_expires_at).isoformat(), actor.role, actor.id, topic, preference, evidence_version]
    digest = hashlib.sha256(json.dumps(source, separators=(",", ":")).encode()).hexdigest()
    return task, topic, preference, digest


def cached(row):
    if row.note:
        return json.loads(row.note)
    # A process may have stopped after reserving an inference. An uncertain
    # call is never repeated for the same evidence and model version.
    grace = timedelta(seconds=max(settings.learning_ai_timeout_seconds + 10, 30))
    if follow.now() - follow.utc(row.created_at) >= grace:
        return NEUTRAL
    return {**NEUTRAL, "source": "pending"}


def prepare(db, actor, task_id, version):
    task, topic, preference, digest = inspect_source(db, actor, task_id, version)
    if not topic:
        return NEUTRAL
    key = "ai-draft-" + digest
    query = select(Event).where(Event.task_id == task.id, Event.kind == "opening_draft", Event.actor_id == actor.id,
                                Event.request_key == key)
    previous = db.scalar(query)
    if previous:
        return cached(previous)
    ai = provider()
    if ai is None:
        return NEUTRAL
    follow.log_event(db, task, "opening_draft", actor_id=actor.id, key=key, digest=digest)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        inspect_source(db, actor, task_id, version)
        previous = db.scalar(query)
        if previous:
            return cached(previous)
        raise
    # Release identity and consent locks while the external service works.
    result = generate(ai, topic, preference)
    _, _, _, current_digest = inspect_source(db, actor, task_id, version)
    if current_digest != digest:
        follow.fail(409, "FOLLOWUP_DRAFT_CHANGED", "顾客确认的要点已变化，请重新核对")
    reservation = db.scalar(query.with_for_update())
    reservation.note = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
    db.commit()
    return result
