"""Desktop compatibility shim for ``dalvik.bytecode``.

Opcode tables describe Dalvik instructions, which have no meaning for a plugin
running on desktop CPython.  :class:`Opcode` keeps the handful of constants
plugins print, :class:`Instruction` records its operands so inspection code does
not crash, and anything that would actually execute bytecode raises.

See ``E:\\moeGram\\xuogram\\runtime\\README.md`` for the compatibility policy.
"""

from __future__ import annotations

from java import UnsupportedOperation, _Unsupported

__all__ = ["Instruction", "Opcode", "UnsupportedOperation"]


class Opcode:
    """``dalvik.bytecode.Opcode`` - a small table of Dalvik opcodes.

    Only the codes plugins reference are present; every name resolves to a
    distinct int via :meth:`get`.
    """

    _by_name: dict = {}

    NOP = 0x00
    MOVE = 0x01
    RETURN_VOID = 0x0E
    RETURN = 0x0F
    INVOKE_VIRTUAL = 0x6E
    INVOKE_SUPER = 0x6F
    INVOKE_DIRECT = 0x70
    INVOKE_STATIC = 0x71
    INVOKE_INTERFACE = 0x72

    @classmethod
    def get(cls, name, default=None):
        """Look a Dalvik opcode up by name; ``default`` when it is unknown."""
        return cls._by_name.get(name, default)

    @classmethod
    def name_of(cls, value, default="nop"):  # noqa: ARG003
        """Opcode names are not tracked per value; returns ``default``."""
        return default


class Instruction:
    """``dalvik.bytecode.Instruction`` - one decoded Dalvik instruction."""

    def __init__(self, opcode=0, registers=None, operands=None):
        self.opcode = opcode
        self.registers = list(registers or ())
        self.operands = list(operands or ())

    @property
    def opcode_name(self):
        return Opcode.get(self.opcode, "opcode_0x%02x" % (self.opcode & 0xFF))

    def execute(self, *args, **kwargs):  # noqa: ARG002
        raise UnsupportedOperation(
            "Dalvik bytecode cannot be executed in xuogram; rewrite this part "
            "for the desktop client"
        )

    def __repr__(self):
        return "Instruction(opcode=0x%02x, registers=%r, operands=%r)" % (
            self.opcode & 0xFF,
            self.registers,
            self.operands,
        )


for _name in (
    "NOP",
    "MOVE",
    "RETURN_VOID",
    "RETURN",
    "INVOKE_VIRTUAL",
    "INVOKE_SUPER",
    "INVOKE_DIRECT",
    "INVOKE_STATIC",
    "INVOKE_INTERFACE",
):
    Opcode._by_name[_name] = getattr(Opcode, _name)
del _name


class _UnsupportedBytecode(_Unsupported):
    _hint = "this dalvik.bytecode class needs an Android runtime"


def __getattr__(name):
    """Unknown ``dalvik.bytecode`` names resolve to a labelled unsupported stub."""
    if name.startswith("_"):
        raise AttributeError(name)
    return type(
        name,
        (_UnsupportedBytecode,),
        {"__doc__": "Android stand-in: dalvik.bytecode.%s is not available in xuogram." % name},
    )