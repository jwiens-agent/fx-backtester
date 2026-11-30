"""Built-in example algorithms (docs/PLAN.md §8 T7, T16, T17).

Each module here defines one built-in algorithm class. `fxbt.discovery`
(T13) scans these modules to register the built-ins by `name`; this
package itself does no registration (it has no import-time side
effects beyond defining the classes), so T13 can discover them the
same way it discovers a user's `algos/*.py` files.
"""

from __future__ import annotations
