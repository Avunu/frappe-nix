"""Escaping for GitHub workflow commands: the ``icon`` command's annotations (§3.3).

In ``github`` output the text (paths and messages, which carry the app's content) is fenced in
``::stop-commands::``, so no line of it runs as a workflow command.
"""


def escape_data(text: str) -> str:
	"""A workflow command's message: GitHub reads ``%``, CR and LF as escapes and line ends."""
	return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def escape_property(text: str) -> str:
	"""A workflow command's property value, where ``:`` and ``,`` also end the value."""
	return escape_data(text).replace(":", "%3A").replace(",", "%2C")
