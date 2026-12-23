"""What PyInstaller starts: the same thing as the `jkbms-native` command."""

import sys

from jkbms_native.__main__ import main

sys.exit(main())
