import streamlit as st
import requests as rq

st.set_page_config(page_title="CCCare", layout="wide")

def main():
    st.title('Table')
    try:
        response = rq.get('http://localhost:5001/api/data')
        response.raise_for_status()
        data = response.json()
        st.write(f"Data from Flask API: {data['data']}")
    except ValueError:
        print('Decoding JSON has failed')

if __name__ == '__main__':
    main()

#streamlit run yourscript.py