# Google Search Console verification

This folder holds the HTML verification file that Google Search Console
gives you when you verify ownership of the site. No file is invented
here — the server only serves a file you put in this folder yourself.

## How to verify (after deploying)

1. Go to [Google Search Console](https://search.google.com/search-console)
   and add the property
   `https://manan-clipping-tool-production.up.railway.app` (URL-prefix
   property — the exact live URL).
2. Choose the **HTML file** verification method. Google gives you a
   file named like `google123abc456def.html` (the name is unique to
   your property — do not guess it) and tells you to upload it to the
   site root.
3. Download that file and put it in this folder (`verification/`),
   unchanged. Commit it and redeploy (a push to GitHub redeploys
   Railway automatically).
4. Back in Search Console, click **Verify**. Google fetches
   `https://manan-clipping-tool-production.up.railway.app/google123abc456def.html`
   and checks the contents match.
5. Leave the file here afterwards — removing it can drop the
   verification.

## How it works

`server.py` has a route `GET /google{tail}` that serves only files in
this folder whose name matches Google's pattern
(`google` + letters/digits/`-`/`_` + `.html`). Anything else under
`/google...` returns 404, and no other files from this folder are ever
served. Do not put anything else in this folder.
