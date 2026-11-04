import streamlit as st

st.set_page_config(page_title="My App", layout="wide")
st.title("My Streamlit App")

name = st.text_input("Your name")
if name:
    st.write(f"Hello, {name}!")