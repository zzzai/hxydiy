"""Rank approved drills and choose a study method for each missed skill."""
import json

from app.core.config import settings
from app.domain.foot_practice_bank import drills_for
from app.services.learning_ai import LearningAIError, LearningAIProvider

METHODS = {
    "locate": "先在图上指认，再用自己的话说出判断依据。",
    "contrast": "逐一对照选项，指出最容易混淆的两处区别。",
    "teach_back": "遮住选项，先向同事口述要点，再对照课程检查。",
}


def recommend_order(skills, *, allow_ai=True):
    fallback = {"skills": list(skills), "source": "course", "methods": {}}
    if not allow_ai or not skills or not settings.learning_ai_ready:
        return fallback
    drills = drills_for(skills)
    context = {"missed": [{"skill": skill, "title": drill["title"], "approved_step": drill["instruction"]}
                          for skill, drill in zip(skills, drills, strict=True)], "methods": METHODS}
    messages = [
        {"role": "system", "content": "为门店技师安排错题复练。从提供的 missed 里按先后安排，每项恰好一次。"
         "考虑哪些识图步骤适合作为后面技能的基础，并为每项选择提供的一个学习方法。"
         "只返回 JSON 对象 {\"drills\":[{\"skill\":\"技能ID\",\"method\":\"方法ID\"}]}。"},
        {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
    ]
    try:
        reply = LearningAIProvider(timeout=min(settings.learning_ai_timeout_seconds, 10)).chat(
            messages, response_format={"type": "json_object"})
        rows = json.loads(reply.content)["drills"]
        order = [item["skill"] for item in rows]
        methods = {item["skill"]: item["method"] for item in rows}
        if len(order) != len(skills) or set(order) != set(skills) or any(m not in METHODS for m in methods.values()):
            return fallback
        return {"skills": order, "methods": methods, "source": "ai"}
    except (LearningAIError, ValueError, KeyError, TypeError):
        return fallback
