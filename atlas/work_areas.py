"""The areas of the user's business Atlas's work belongs to, as the Work section shows them
(`.scratch/work-areas/spec.md`). "Area" alone means a code area in the engine
(`registry_<area>.py`), so this type is `WorkArea`; on the wire the field is `area`. A leaf, so
every layer may import it."""

from typing import Literal

type WorkArea = Literal["make", "sales", "marketing", "finance", "operations"]
