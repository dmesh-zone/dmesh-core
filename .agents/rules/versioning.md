# Versioning & Release Notes

When bumping a version or producing release notes:

1. **Keep versions in sync**: The root `pyproject.toml` (`dmesh-core`) version must always match `packages/dmesh-sdk/pyproject.toml` (`dmesh-sdk`). Update both files together.
2. **Update `RELEASE_NOTES.md`**: Add a new dated section (`## 🚀 [vX.Y.Z] - YYYY-MM-DD`) at the top of `RELEASE_NOTES.md` summarizing the changes since the previous release.
