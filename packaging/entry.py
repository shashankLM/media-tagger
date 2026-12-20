"""PyInstaller's entry point: the frozen app runs what the ``media-tagger`` command runs."""

from media_tagger.app import main

raise SystemExit(main())
