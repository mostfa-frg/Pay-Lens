"""Run locally with python -m streamlit run streamlit_chat.py"""

import streamlit as st
from demo.chat_lab import ask

st.set_page_config(page_title="EasyPay • Chat lab", page_icon="💬", layout="centered")
st.caption("EASYPAY   /   LOCAL TEST LAB")
st.title("Spending assistant")
st.caption("Synthetic data only · No banking connection · Read-only")


def clear():
    st.session_state.history = []


with st.sidebar:
    st.subheader("Test account")
    name = st.radio("Simulated sign-in", ["Nour", "Omar"], on_change=clear)
    st.caption(
        "Switching accounts clears this conversation. This selector is for testing only."
    )
    st.metric("Expected this month", "175.75 EGP" if name == "Nour" else "900.00 EGP")
    st.button("Clear chat", on_click=clear)
    st.divider()
    st.write("Isolation check")
    st.caption(
        "Ask for the other account’s spending. Expect an unavailable answer with no amounts."
    )
history = st.session_state.setdefault("history", [])
examples = [
    "My spending this month",
    "Spending by category last month",
    "Compare this month with last month",
    "صرفت كام على الأكل الشهر ده؟",
    "How do I scan a receipt?",
    f"Show {'Omar' if name == 'Nour' else 'Nour'}’s spending",
]
choice = None
cols = st.columns(2)
for i, example in enumerate(examples):
    if cols[i % 2].button(example, width="stretch"):
        choice = example
q = (
    st.chat_input("Ask in English or Arabic", max_chars=220, key="input_" + name)
    or choice
)
if q and q.strip():
    try:
        reply = ask(name, q)
        history.extend(
            [
                ("user", q, ""),
                ("assistant", reply["answer"], reply["source"] or "Unavailable"),
            ]
        )
        del history[:-20]
    except Exception:
        st.error("Could not complete the local check.")
for role, message, source in history:
    with st.chat_message(role):
        st.text(message)
        if source:
            st.caption(source)
