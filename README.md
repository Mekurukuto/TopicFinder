# Topic Gap Finder

Paste your blog and your competitors' blogs. Get topics they cover that you don't,
with a keyword and a draft title for each. No AI API.

## Publish it (free)

1. On GitHub, create a new repository and upload `app.py`, `core.py`, `requirements.txt` and `README.md`.
2. Go to https://share.streamlit.io and sign in with GitHub.
3. Create an app, pick your repository, set the main file to `app.py`, then deploy.

GitHub Pages will not work: it can't run Python, and browsers block reading other sites.

## Run it on your computer

    pip install -r requirements.txt
    streamlit run app.py

## Keywords

The app looks up each topic in Google's autocomplete suggestions automatically. No account or payment.
This does not give search volume, and the endpoint is unofficial: Google may limit or change it.
Up to 100 topics are checked per run.

## Limits

- Keywords and titles come from rules applied to competitor titles. Edit them before publishing.
- Matching compares words, so it can miss topics phrased very differently.
- Some sites block automated visitors or load posts only with JavaScript; they may show few or no posts.
- For sites read through a sitemap, titles are rebuilt from the page address.
