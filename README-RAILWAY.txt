VIDLORA — ONE-PROJECT RAILWAY RELEASE
====================================

This ZIP contains the Vidlora website AND its video API in one Railway service.
It is prepared for the responsive app-first design: Android download button,
iPhone/iOS coming-soon button, online video tool, screenshots, features, FAQ,
AdSense files and privacy page.

IMPORTANT ABOUT THE DOWNLOAD TOOL
---------------------------------
- The website can open/save direct public MP4/WebM/MOV/M4V/OGG/OGV file links.
- YouTube, Instagram and TikTok links are sent to the included yt-dlp backend.
- The backend returns only one real available option (up to 720p); it does not
  invent quality choices.
- Social-media compatibility is NOT guaranteed. Platforms can block automated
  requests, require sign-in, or prohibit downloads.
- No private-video, login, DRM or restriction bypass is included.
- Vidlora does not remove watermarks already embedded in source videos.

DEPLOY THIS ZIP ON RAILWAY
-------------------------
Railway deploys source from a GitHub repository or a local directory/CLI. The
Dockerfile is already at the root of this project.

1. Extract this ZIP on your computer.
2. Create a new GitHub repository for this project (keep it private if you prefer).
3. Upload ALL files and folders from the extracted vidlora-railway-ready folder
   into the ROOT of that repository. Do not upload the ZIP file itself.
4. Open Railway and choose New Project -> Deploy from GitHub Repo.
5. Select the repository you just created. Railway will detect the root
   Dockerfile and build the service.
6. When the service is deployed, open its Settings -> Networking -> Generate
   Domain. Railway will give you a public URL.
7. Open the service's Variables tab and add this ONE required variable:

   VIDLORA_SIGNING_KEY = a long private random value (at least 40 characters)

   Keep this value private and do not change it after launch. It keeps temporary
   download links valid across restarts. The other settings already have safe
   defaults in the project.
8. Open your Railway URL followed by /health. It should show JSON containing:

   "ok": true
   "downloads_enabled": true

9. Open the Railway URL itself. The Vidlora website should appear. Test the
   "Try a real sample download" button first; then test a public video link you
   own or have permission to save.

CUSTOM DOMAIN (vidlora.download)
--------------------------------
If you want the new Railway website to use https://vidlora.download, add that
custom domain in the Railway service's Settings -> Networking and follow the
DNS records Railway displays. Your domain currently may still point to Netlify;
change DNS only when you are ready to move the live website to Railway.

APP DOWNLOAD BUTTONS
--------------------
- Android is already connected to your APK release:
  https://github.com/noekj0/vidlora-download/releases/download/v3.8.1/app-release.apk
- iPhone / iOS is intentionally shown as "Coming soon" because no official App
  Store URL has been provided. When you have one, put it in IOS_APP_URL inside
  web/config.js and redeploy.
- If you publish the Android app on Google Play later, put its real listing URL
  in GOOGLE_PLAY_URL inside web/config.js.

ADSENSE
-------
The AdSense script and ads.txt file are included from the previous website
release. AdSense approval is controlled by Google; adding the code does not
mean ads are approved or will display. Check consent requirements for your
visitors before enabling personalized ads.

IF A SOCIAL DOWNLOAD FAILS
--------------------------
A successful /health check proves the Railway service is running, not that a
specific social-media link can be extracted. If a link fails, the platform may
have blocked the server or changed its delivery method. Check Railway Deploy
Logs for the actual error. If a temporary download link expires, check the
video link again to create a fresh one.

PROJECT FILES
-------------
Dockerfile             Builds Python + Node.js + FFmpeg runtime for yt-dlp.
app.py                 Serves the website and the /api/resolve + /api/download API.
requirements.txt        Python dependencies.
web/                   Complete website, app screenshots, AdSense files and policy.
.env.example            Environment variable names and defaults for reference.
