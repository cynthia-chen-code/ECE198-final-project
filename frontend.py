import streamlit as st
import requests as rq
import pandas as pd
import app 


API_URL = "http://127.0.0.1:5000"

st.set_page_config(page_title="CCCare", layout="wide")
st.title('Table')

def main():
    try:
        response = rq.get('http://localhost:5001/api/data')
        response.raise_for_status()
        data = response.json()
        st.write(f"Data from Flask API: {data['data']}")
    except ValueError:
        print('Decoding JSON has failed')

@st.cache_data(ttl=10)
def load_data():
    r = rq.get(f"{API_URL}/api/data", timeout=10)
    r.raise_for_status()
    return pd.DataFrame(r.json())

try:
    df = load_data()
    st.dataframe(df, width="stretch", height = "content", hide_index=True)
except rq.exceptions.RequestException as e:
    st.error(f"Could not reach the Flask API: {e}")

if st.button("Refresh"):
    st.cache_data.clear()
    st.rerun()

if __name__ == '__main__':
    main()

#streamlit run frontend.py