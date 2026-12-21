App branding files:

- `app_icon.png`: used for the window icon when running `python main.py` and in packaged builds.
- `app_icon.ico`: embedded into the Windows `.exe` during `build.bat` and GitHub Actions builds.
- `app_icon.icns`: not present yet. If added, `mkvsyncdub.spec` uses it as the macOS build icon (for example for a future `.app` bundle).

Both `build.bat` and the GitHub release workflow build through `mkvsyncdub.spec`, so local and release builds always use the same icons.

GitHub repository branding is separate from the codebase:

- Repo avatar / org avatar: set in GitHub settings.
- Social preview image: set in repository `Settings -> General -> Social preview`.
- The main README shows `app_icon.png` at the top.
