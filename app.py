import pandas as pd
import streamlit as st

from core import add_keywords, find_gaps, get_posts

st.set_page_config(page_title="Topic Gap Finder", layout="wide")
st.title("Topic Gap Finder")
st.caption("Finds topics your competitors wrote about that you haven't. No AI API.")

with st.form("sites"):
    mine = st.text_input("Your blog", placeholder="https://chatblink.com/blog/")
    others = st.text_area("Competitor blogs, one per line (up to 8)",
                          placeholder="https://chatix.chat/blog/\nhttps://meetyou.me/posts/")
    run = st.form_submit_button("Find topics")


@st.cache_data(ttl=3600, show_spinner=False)
def cached_posts(url):
    return get_posts(url)


if run:
    sites = [s.strip() for s in others.splitlines() if s.strip()][:8]
    if not mine.strip() or not sites:
        st.error("Add your blog and at least one competitor.")
        st.stop()
    with st.spinner("Reading your blog..."):
        my_posts, note = cached_posts(mine)
    if not my_posts:
        st.error(f"Couldn't read your blog ({note}), so gaps can't be checked.")
        st.stop()
    st.write(f"**Your blog:** {len(my_posts)} posts ({note})")
    found = {}
    for site in sites:
        with st.spinner(f"Reading {site}..."):
            posts, note = cached_posts(site)
        st.write(f"**{site}:** {len(posts)} posts ({note})")
        if posts:
            found[site.split("//")[-1].split("/")[0].removeprefix("www.")] = posts
    with st.spinner("Getting keywords from Google suggestions (about a minute or two)..."):
        titles = list(my_posts.values())
        st.session_state.rows = add_keywords(find_gaps(titles, found), titles)

if "rows" in st.session_state:
    df = pd.DataFrame(st.session_state.rows)
    if df.empty:
        st.info("No new topics found.")
        st.stop()
    st.subheader(f"{len(df)} topic ideas")
    if (df["Priority"] == "Not checked").any():
        st.warning("Google didn't answer some lookups. Try again later.")
    st.caption("Priority reflects Google suggestions and competitor coverage. It is not search volume.")
    st.dataframe(df, hide_index=True, column_config={"Their URL": st.column_config.LinkColumn()})
    # Stop spreadsheet apps from running scraped text as a formula.
    safe = df.apply(lambda col: col.map(
        lambda v: "'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v))
    st.download_button("Download results (CSV)", safe.to_csv(index=False), "topics.csv")
