import streamlit as st
import requests as rq

st.set_page_config(page_title="My App", layout="wide")
st.title("My Streamlit App")

name = st.text_input("Your name")
if name:
    st.write(f"Hello, {name}!")

def main():
    st.title('Streamlit Frontend for Flask API')
    response = rq.get('http://localhost:5000/api/data')
    data = response.json()
    st.write(f"Data from Flask API: {data['data']}")

if __name__ == '__main__':
    main()