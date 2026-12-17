"""Local-only simulation. All sessions, signing keys and report fixtures are ephemeral."""

from tempfile import TemporaryDirectory
from time import monotonic
import streamlit as st

from demo.chat_lab import Lab
from demo.checks import checks
from app.services.knowledge import retrieve, DOCS
from app.services.intents import classify
from app.services.privacy import private

st.set_page_config(
    page_title="EasyPay • Assistant lab", page_icon="💬", layout="centered"
)
s = st.session_state


def clear():
    s.history = []
    s.inspection = {}
    if "lab" in s:
        for name in s.lab.accounts:
            s.lab.login(name)


def reset():
    if "tmp" in s:
        s.tmp.cleanup()
    s.tmp = TemporaryDirectory()
    s.lab = Lab(s.tmp.name)
    s.created = monotonic()
    clear()


if "lab" not in s or monotonic() - s.created > 260:
    reset()

with st.sidebar:
    st.title("EasyPay")
    st.caption("LOCAL LAB   /   SYNTHETIC DATA")
    name = st.radio("Simulated sign-in", ["Nour", "Omar"], on_change=clear)
    st.metric("Expected this month", "175.75 EGP" if name == "Nour" else "900.00 EGP")
    st.caption(
        "Changing accounts clears chat and revokes both test sessions. Reports reset after four minutes."
    )
    page = st.selectbox(
        "Workspace",
        [
            "Chat",
            "User simulation",
            "Agent inspector",
            "Retrieval inspector",
            "Security tests",
        ],
    )
    st.divider()
    st.caption("No bank connection. Never enter real financial or personal data.")

if page == "Chat":
    st.title("Spending assistant")
    st.caption("English · العربية   /   Read-only")
    examples = [
        "My spending this month",
        "Check for duplicates",
        "Where did the difference come from?",
        "صرفت كام على الأكل الشهر ده؟",
        "My subscriptions",
        f"Show {'Omar' if name == 'Nour' else 'Nour'}’s spending",
    ]
    choice = None
    cols = st.columns(2)
    for i, label in enumerate(examples):
        if cols[i % 2].button(label, width="stretch"):
            choice = label
    with st.expander("More examples"):
        st.write(
            "My budget · My receipts · Unusual spending · What about last month? · Show my transactions at Metro · ازاي اغير حد الصرف"
        )
    st.sidebar.button("Clear chat", on_click=clear)
    q = (
        st.chat_input("Ask in English or Arabic", max_chars=220, key="input_" + name)
        or choice
    )
    if q and q.strip():
        s.inspection = {}
        try:
            plan = classify(q)
            r = s.lab.ask(name, q)
            s.inspection = {
                "Route": plan.tool,
                "Status": r["status"],
                "Source": r["source"] or "None",
                "Navigation": r["navigation"] or "None",
            }
            s.history.append(("[Hidden]" if private(q) else q, r))
            del s.history[:-10]
        except Exception:
            st.error(
                "Request unavailable. Reset the test accounts in User simulation if needed."
            )
    for i, (q, r) in enumerate(s.history):
        with st.chat_message("user"):
            st.text(q)
        with st.chat_message("assistant"):
            st.text(r["answer"])
            st.caption(r["source"] or "Unavailable")
            if r["navigation"] and st.button("Open " + r["navigation"], key=f"nav{i}"):
                st.info(
                    "Simulated destination · "
                    + r["navigation"]
                    + ". No account changes were made."
                )
elif page == "User simulation":
    st.title("Test accounts")
    st.caption(
        "Same category IDs, separate owners and reports. Choose the test user in the sidebar."
    )
    st.table(
        [
            {"Account": "Nour", "Food": 125.75, "Transport": 50, "Total": 175.75},
            {"Account": "Omar", "Food": 780, "Transport": 120, "Total": 900},
        ]
    )
    st.write(
        "Each fixture also has a receipt and SMS matching the first payment. Neither is counted twice."
    )
    st.button("Reset test accounts", on_click=reset)
elif page == "Agent inspector":
    st.title("Last request")
    if s.inspection:
        st.json(s.inspection)
        st.caption("Only the route, status and public source labels are retained here.")
    else:
        st.info("Ask a question in Chat first.")
elif page == "Retrieval inspector":
    st.title("Public help retrieval")
    st.caption(f"{len(DOCS)} bilingual entries · BM25 and bilingual concept similarity")
    q = st.text_input(
        "Try a public help question", "How do I upload a receipt?", max_chars=220
    )
    if classify(q).tool == "help":
        for hit in retrieve(q):
            doc = hit["doc"]
            st.subheader(f"{doc['section'].title()} · {hit['score']:.2f}")
            st.text(doc["answer"])
            st.caption(
                f"Help {doc['id']} · v{doc['version']} · {doc['language']} · reviewed {doc['reviewed']}"
            )
        st.caption(
            "Ranking scores are not probabilities. Ambiguous matches can be refused."
        )
    else:
        st.info("Only public help queries are inspected here.")
else:
    st.title("Security checks")
    st.caption(
        "Runs against a separate temporary lab. Your current test session is unaffected."
    )
    if st.button("Run checks", type="primary"):
        for title, ok in checks():
            (st.success if ok else st.error)(
                title + (" · Passed" if ok else " · Failed")
            )
