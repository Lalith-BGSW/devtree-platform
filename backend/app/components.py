"""What each component's documents call things. A new component is a new entry here, not new code.
Nothing here names a SoC, a board or a project."""
import re

COMPONENTS = {
    "USB": {
        "prefix": "USB",                 # controllers are written [USB0], [USB1] ...
        "core_key": "core_base",         # the register block that holds the controller's own address
        "core_hint": r"dwc_usb3|ssusb",  # words that mark the controller's own line in a memory map
        "rename": {"irq": "dwc3"},       # the document's name -> the name the check uses
        "skip": ["sps"],                 # listed in the document but not a device-tree interrupt
        "address_question": "base address of the {ordinal} USB controller",
        "address_terms": "memory map memory addresses base address register block",   # words a document uses for the page that lists addresses
    },
}

ORDINALS = [("primary", "prim", "pri", "first", "1st"), ("secondary", "second", "sec", "2nd"), ("tertiary", "third", "ter", "3rd"), ("quaternary", "fourth", "4th")]
NAMES = ["primary", "secondary", "tertiary", "quaternary"]


def ordinal_of(text):
    """0 for 'Primary USB Controller Interrupts', 1 for 'USB3_2ND_DWC_USB3' ... or None when no ordinal word is in the text"""
    words = set(re.split(r"[^a-z0-9]+", str(text).lower()))
    for i, group in enumerate(ORDINALS):
        if words & set(group):
            return i
    return None
