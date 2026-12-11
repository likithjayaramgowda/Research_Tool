"""The upload limits (R4), in one place.

Both the API and the worker read these, and the database enforces the per-file one on the
`papers` storage bucket. A test (`packages/core/tests/test_limits.py`) fails if the bucket's
limit in the migrations stops matching `MAX_FILE_BYTES`, so the code and the database cannot
drift apart.

The numbers are exact and in binary units (MiB, 1024 * 1024 bytes). The interface may keep
saying "20 MB" and "50 MB" in plain language.
"""

from __future__ import annotations

MIB = 1024 * 1024

#: The largest single PDF: 20 MiB (20,971,520 bytes).
MAX_FILE_BYTES = 20 * MIB

#: The most a single student may store in total: 50 MiB (52,428,800 bytes).
MAX_STUDENT_BYTES = 50 * MIB

#: The most papers a single student may upload.
MAX_PAPERS = 30

#: The most pages a single paper may have.
MAX_PAGES = 60

#: Topics (collections) one student may have (D40). The database trigger enforces it.
MAX_TOPICS = 10
