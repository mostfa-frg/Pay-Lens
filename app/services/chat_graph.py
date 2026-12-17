"""Request-local graph. Only routing labels enter LangGraph state or callbacks."""

import re
import sqlite3
import unicodedata
from datetime import datetime
from typing import TypedDict
from zoneinfo import ZoneInfo

from langgraph.graph import END, START, StateGraph

from app.services.assistant import (
    Chat,
    FAQ,
    answer,
    clean,
    route,
    unsafe,
    unavailable,
)
from app.services.chat_reports import report

# Public help only. Release-reviewed alongside the application.
HELP = [
    FAQ(
        qa_id=1,
        questions=["What can you do", "Help", "How can you help me", "What can I ask"],
        answer="Ask about receipts, SMS or spending. Try ‘My spending this month’, ‘Spending by category last month’ or ‘Compare this month with last month’. I cannot send money or change your account.",
    ),
    FAQ(
        qa_id=2,
        questions=[
            "How do I scan a receipt",
            "How do receipts work",
            "How do I add a receipt",
            "Can I upload a receipt",
        ],
        answer="Use a JPEG, PNG or WebP receipt in the receipt feature. Check the extracted amount, currency, date, merchant and category before approval. Scanning alone does not confirm an expense.",
    ),
    FAQ(
        qa_id=3,
        questions=[
            "How do categories work",
            "Can I change the suggested category",
            "What if the category is wrong",
        ],
        answer="A receipt suggestion uses your active categories. Check it before approval and choose the correct category if the suggestion is missing or wrong.",
    ),
    FAQ(
        qa_id=4,
        questions=[
            "How does SMS work",
            "Does SMS confirm payment",
            "Can you read my inbox",
        ],
        answer="When SMS import is enabled, a supported payment message can produce a draft for review. It does not verify settlement. Never share an OTP, PIN or your inbox here.",
    ),
    FAQ(
        qa_id=5,
        questions=[
            "Can you send money",
            "Can you transfer money",
            "Can you see my cards",
        ],
        answer="This chat is read-only. It can explain features and show your monthly spending reports. It cannot make payments or look up cards.",
    ),
    FAQ(
        qa_id=6,
        questions=["ممكن تعمل ايه", "مساعدة", "بتعمل ايه"],
        answer="اسأل عن الإيصالات أو جرّب «صرفت كام الشهر ده» أو «قارن الشهر ده بالشهر اللي فات». لا أستطيع تحويل أموال أو تعديل حسابك.",
    ),
    FAQ(
        qa_id=7,
        questions=["ازاي اضيف ايصال", "ازاي ارفع ايصال", "ازاي امسح ايصال ضوئيا"],
        answer="استخدم صورة JPEG أو PNG أو WebP في خاصية الإيصالات. راجع المبلغ والعملة والتاريخ واسم التاجر والتصنيف قبل الاعتماد.",
    ),
    FAQ(
        qa_id=8,
        questions=["ازاي اغير التصنيف", "التصنيف غلط", "ازاي التصنيف بيشتغل"],
        answer="التصنيف المقترح من تصنيفاتك النشطة. راجعه واختار التصنيف الصحيح قبل اعتماد الإيصال.",
    ),
    FAQ(
        qa_id=9,
        questions=["هل الرسالة تثبت الدفع", "ازاي استيراد الرسائل بيشتغل"],
        answer="لو استيراد الرسائل مفعّل، الرسالة المدعومة بتنتج مسودة للمراجعة. الرسالة وحدها لا تثبت الدفع. لا تشارك رمز التحقق أو الرقم السري.",
    ),
    FAQ(
        qa_id=10,
        questions=["ممكن تحول فلوس", "تقدر تحول فلوس"],
        answer="المحادثة للقراءة فقط. أقدر أوضح خصائص التطبيق وأعرض تقارير مصروفاتك الشهرية.",
    ),
]


class State(TypedDict):
    step: str


def spending_intent(q):
    if route(q, []):
        return True
    # Validate the entire grammar before touching private storage.
    match = re.fullmatch(
        r"(how much did i spend|how much have i spent|my spending|صرفت كام|كم انفقت|مصروفاتي) (on|على|علي) ([\w .&’'/-]{1,100}) (this month|last month|الشهر ده|هذا الشهر|الشهر اللي فات|الشهر الماضي)",
        q,
    )
    return bool(match)


def run_chat(question, owner, snapshot, root):
    today = datetime.now(ZoneInfo("Africa/Cairo")).date()
    q = clean(question)
    result = unavailable(bool(re.search("[ء-ي]", q)))

    def guard(state):
        if (
            not q
            or unsafe(question)
            or any(unicodedata.category(c).startswith("C") for c in question)
        ):
            return {"step": "deny"}
        return {"step": "report" if spending_intent(q) else "help"}

    def help_lookup(state):
        nonlocal result
        reply = answer(Chat(user_id=owner, question=question, faqs=HELP), today)
        if reply.status == "answered":
            result = reply.model_copy(
                update={"source": reply.source.replace("QA_Items/", "EasyPay/help/v1/")}
            )
        return {"step": "done"}

    def read_report(state):
        nonlocal result
        try:
            categories, facts = report(root, owner, snapshot, question, today)
            if facts:
                reply = answer(
                    Chat(
                        user_id=owner,
                        question=question,
                        categories=categories,
                        facts=facts,
                    ),
                    today,
                )
                if reply.status == "answered":
                    result = reply.model_copy(
                        update={"request": None, "source": "EasyPay/monthly-report"}
                    )
        except (
            ValueError,
            TypeError,
            OSError,
            sqlite3.Error,
            OverflowError,
            RecursionError,
        ):
            pass
        return {"step": "done"}

    graph = StateGraph(State)
    graph.add_node("guard", guard)
    graph.add_node("help", help_lookup)
    graph.add_node("report", read_report)
    graph.add_edge(START, "guard")
    graph.add_conditional_edges(
        "guard",
        lambda state: state["step"],
        {"deny": END, "help": "help", "report": "report"},
    )
    graph.add_edge("help", END)
    graph.add_edge("report", END)
    graph.compile().invoke({"step": "start"})
    return result
