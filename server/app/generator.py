"""Turns a song into a preset with Claude.

Claude may research the song's guitar tone with web search, then must finish by calling the
`submit_preset` tool (strict schema). The server checks the chain against the amp's limits and,
if something is wrong, sends the problems back as the tool result so Claude can fix them.

A tool is used for the answer instead of JSON output mode (`output_config.format`) because web
search results carry citations, which JSON output mode doesn't accept.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field

import anthropic

from .catalog import CPU_BUDGET, SLOT_COUNT, Catalog

log = logging.getLogger("pocket_amp.generator")

# Models that accept the server-side refusal fallback (`fallbacks: "default"`).
FALLBACK_MODELS = {"claude-opus-5-5", "claude-opus-5", "claude-fable-5-2", "claude-fable-5-1", "claude-sonnet-5-5"}
FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_ROUNDS = 8      # model calls per generation: searches resumed, fixes after a refused chain, reminders


class GenerationError(Exception):
    pass


@dataclass
class Request:
    song: str
    artist: str = ""
    guitar: str = ""          # e.g. "Strat, single coils" or "Les Paul, humbuckers"
    notes: str = ""           # e.g. "the solo tone", "live version", "less gain"


@dataclass
class Result:
    preset: dict              # normalized key-based preset
    song: str
    artist: str
    notes: str                # why these settings
    tips: str                 # what to do on the guitar (pickup, tone knob, technique)
    sources: list[dict] = field(default_factory=list)   # [{"title", "url"}] from web search
    model: str = ""
    usage: dict = field(default_factory=dict)


def _env_bool(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    return default if v is None else v.strip().lower() in ("1", "true", "yes", "on")


class Generator:
    def __init__(self, catalog: Catalog, client: anthropic.Anthropic | None = None):
        self.catalog = catalog
        self.model = os.environ.get("CLAUDE_MODEL", "claude-opus-5-5").strip()
        self.effort = os.environ.get("CLAUDE_EFFORT", "medium").strip()
        self.web_search = _env_bool("WEB_SEARCH", True)
        self.web_search_uses = int(os.environ.get("WEB_SEARCH_MAX_USES", "4"))
        self.fallbacks = _env_bool("CLAUDE_FALLBACKS", True) and self.model in FALLBACK_MODELS
        self._client = client
        self.system = self._system_prompt()
        self.tools = self._tools()

    @property
    def configured(self) -> bool:
        return self._client is not None or bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))

    @property
    def client(self) -> anthropic.Anthropic:
        if self._client is None:
            self._client = anthropic.Anthropic()   # ANTHROPIC_API_KEY from the container's environment
        return self._client

    # ------------------------------------------------------------------ prompt and tools
    def _system_prompt(self) -> str:
        return f"""You design presets for Pocket amp, a small digital guitar amp, so that a player can get close to the guitar tone of a given song.

The amp runs a chain of up to {SLOT_COUNT} blocks, processed in order. Rules:
- At most one amp block and at most one cab block.
- The sum of the blocks' cpu costs must stay at or below {CPU_BUDGET}, counting bypassed blocks.
- Use only the blocks and parameter keys listed below, with values in the listed ranges. Choice parameters take the number of the choice.
- A typical order is: dynamics, drive, amp, cab, EQ, modulation, delay, reverb, utility. The exception is the wah: put it before the drives and the amp, as on a real pedalboard. There is no expression pedal: use the wah's Auto mode for a picking-controlled wah and Fixed for a parked (cocked) wah.
- Parameters you leave out get their default value, but set every parameter that matters for the tone.
- Add blocks that the song needs only in some parts (a boost for the solo, a delay for the bridge) bypassed (enabled false) and say so in the tips.
- tempo_bpm is the song's tempo; tempo-synced delays and tremolos follow it.
- level_db trims the preset's output (-20 to +6 dB); keep it near 0 unless the chain is much louder or quieter than a clean preset.

How to work:
- Think about which guitar, amp, pedals and settings were used on the recording. If you're not sure, search the web; prefer interviews, rig rundowns and gear sites over forum guesses.
- Map that gear onto the closest blocks here. The amps are models of classic circuits; pick by character (tweed/small combo breakup, blackface sparkling clean, class-A chime, British plexi crunch, 80s British crunch, dumble-style overdrive, Californian smooth lead, modern high gain, all-tube bass head), not by name. For a bass part, use the bass amp with a bass cab (8x10 or 1x15) and open the cab's low cut to about 30 Hz.
- Finish by calling `submit_preset` exactly once with the preset. Name it after the song (at most 23 characters).
- In `notes` (2 to 4 sentences) explain the main choices and which original gear they stand in for. In `tips`, say what to do on the guitar: pickup position, volume and tone knobs, picking, and which bypassed blocks to switch on when.
- If the song has no electric guitar, or you can't identify it, still submit your best guess for its style and say so in the notes.

# Blocks
{self.catalog.describe()}
"""

    def _tools(self) -> list[dict]:
        blocks = sorted(b.key for b in self.catalog.generatable())
        param_keys = sorted({p.key for b in self.catalog.generatable() for p in b.params})
        submit = {
            "name": "submit_preset",
            "description": "Submit the finished preset. The server checks it against the amp's limits; "
                           "if it's refused, the result lists the problems to fix, and you call this tool again.",
            "strict": True,
            "input_schema": {
                "type": "object",
                "properties": {
                    "song": {"type": "string", "description": "Song title, as identified"},
                    "artist": {"type": "string", "description": "Artist, as identified"},
                    "name": {"type": "string", "description": "Preset name, at most 23 characters"},
                    "tempo_bpm": {"type": "number"},
                    "level_db": {"type": "number"},
                    "slots": {
                        "type": "array",
                        "description": f"The chain in signal order, at most {SLOT_COUNT} blocks",
                        "items": {
                            "type": "object",
                            "properties": {
                                "block": {"type": "string", "enum": blocks},
                                "enabled": {"type": "boolean"},
                                "params": {
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "properties": {
                                            "key": {"type": "string", "enum": param_keys},
                                            "value": {"type": "number"},
                                        },
                                        "required": ["key", "value"],
                                        "additionalProperties": False,
                                    },
                                },
                            },
                            "required": ["block", "enabled", "params"],
                            "additionalProperties": False,
                        },
                    },
                    "notes": {"type": "string"},
                    "tips": {"type": "string"},
                },
                "required": ["song", "artist", "name", "tempo_bpm", "level_db", "slots", "notes", "tips"],
                "additionalProperties": False,
            },
        }
        tools: list[dict] = [submit]
        if self.web_search:
            tools.insert(0, {"type": "web_search_20260318", "name": "web_search", "max_uses": self.web_search_uses})
        return tools

    # ------------------------------------------------------------------ generation
    def generate(self, req: Request) -> Result:
        ask = f"Song: {req.song.strip()}"
        if req.artist.strip():
            ask += f"\nArtist: {req.artist.strip()}"
        if req.guitar.strip():
            ask += f"\nMy guitar: {req.guitar.strip()}"
        if req.notes.strip():
            ask += f"\nWhat I want: {req.notes.strip()}"
        messages: list = [{"role": "user", "content": ask}]
        sources: dict[str, str] = {}
        usage = {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0, "web_searches": 0}

        for _ in range(MAX_ROUNDS):
            response = self._call(messages)
            _add_usage(usage, response)
            _collect_sources(response, sources)
            messages.append({"role": "assistant", "content": response.content})

            if response.stop_reason == "refusal":
                raise GenerationError("Claude declined to make this preset.")
            if response.stop_reason == "pause_turn":       # a long web search turn: let the server continue it
                continue
            if response.stop_reason == "max_tokens":
                raise GenerationError("Claude's answer was cut off; try again.")

            call = next((b for b in response.content if b.type == "tool_use" and b.name == "submit_preset"), None)
            if call is None:
                messages.append({"role": "user", "content": "Please call submit_preset with the preset now."})
                continue

            data = call.input if isinstance(call.input, dict) else {}
            preset, errors = self.catalog.normalize(data, strict=True)
            if not preset["slots"]:
                errors.append("The chain is empty.")
            if errors:
                log.info("chain refused, asking for a fix: %s", errors)
                messages.append({"role": "user", "content": [{
                    "type": "tool_result", "tool_use_id": call.id, "is_error": True,
                    "content": "The amp can't run this preset:\n- " + "\n- ".join(errors) + "\nFix it and call submit_preset again.",
                }]})
                continue

            return Result(
                preset=preset,
                song=str(data.get("song") or req.song).strip(),
                artist=str(data.get("artist") or req.artist).strip(),
                notes=str(data.get("notes") or "").strip(),
                tips=str(data.get("tips") or "").strip(),
                sources=[{"title": t, "url": u} for u, t in sources.items()],
                model=getattr(response, "model", self.model),
                usage=usage,
            )
        raise GenerationError("Claude didn't produce a valid preset; try again or add details.")

    def _call(self, messages: list):
        kwargs = dict(
            model=self.model,
            max_tokens=16000,
            # The system prompt (rules + catalog) is the same for every song: cache it.
            system=[{"type": "text", "text": self.system, "cache_control": {"type": "ephemeral"}}],
            tools=self.tools,
            messages=messages,
        )
        if self.effort:
            kwargs["output_config"] = {"effort": self.effort}
        try:
            if self.fallbacks:
                return self.client.beta.messages.create(betas=[FALLBACK_BETA], fallbacks="default", **kwargs)
            return self.client.messages.create(**kwargs)
        except anthropic.AuthenticationError as e:
            raise GenerationError("The Anthropic API key is missing or invalid (ANTHROPIC_API_KEY).") from e
        except anthropic.PermissionDeniedError as e:
            raise GenerationError(f"The API key can't use this model or feature: {e.message}") from e
        except anthropic.NotFoundError as e:
            raise GenerationError(f"Unknown model `{self.model}` (CLAUDE_MODEL).") from e
        except anthropic.RateLimitError as e:
            raise GenerationError("Rate limited by the Claude API; try again in a minute.") from e
        except anthropic.BadRequestError as e:
            if "credit balance" in str(e.message).lower():
                raise GenerationError("The Anthropic account has no API credits left.") from e
            raise GenerationError(f"Claude API rejected the request: {e.message}") from e
        except anthropic.APIStatusError as e:
            raise GenerationError(f"Claude API error {e.status_code}; try again.") from e
        except anthropic.APIConnectionError as e:
            raise GenerationError("Can't reach the Claude API from the server.") from e


def _add_usage(total: dict, response) -> None:
    u = getattr(response, "usage", None)
    if u is None:
        return
    total["input_tokens"] += (getattr(u, "input_tokens", 0) or 0) + (getattr(u, "cache_creation_input_tokens", 0) or 0)
    total["output_tokens"] += getattr(u, "output_tokens", 0) or 0
    total["cache_read_input_tokens"] += getattr(u, "cache_read_input_tokens", 0) or 0
    stu = getattr(u, "server_tool_use", None)
    total["web_searches"] += (getattr(stu, "web_search_requests", 0) or 0) if stu else 0


def _collect_sources(response, sources: dict[str, str]) -> None:
    for b in response.content:
        if b.type != "web_search_tool_result":
            continue
        content = getattr(b, "content", None)
        if not isinstance(content, list):      # an error object, not a result list
            continue
        for r in content:
            url = getattr(r, "url", None)
            if url and url not in sources and len(sources) < 12:
                sources[url] = getattr(r, "title", "") or url
