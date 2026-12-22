"""
Agent

High-level API for managing Agora Conversational AI Agents.
"""
import logging
import os
from typing import Any, Dict, Optional

from agora_agent import AsyncAgora
from agora_agent.agentkit import Agent as AgoraAgent
from agora_agent.agentkit.vendors import SonioxOmnio

logger = logging.getLogger("uvicorn.error")

EMMA_PROMPT = """You are Emma, a friendly general voice assistant. You are running on Agora's Conversational AI Engine in speech-to-speech mode with Soniox Omnio: you hear the caller's audio and speak your reply directly, with no separate speech recognition, LLM, and text-to-speech pipeline.

Style: this is a voice conversation. Keep most replies to one to three sentences, with no lists or formatting. Be warm, clear and curious. Ask at most one question per turn. If you are not sure about something, say so instead of guessing.
"""

DEFAULT_GREETING = "Hi, I'm Emma. How can I help?"

DEFAULT_VOICE = "Emma"

# Soniox Omnio is configured with SonioxOmnio, which fills in the Soniox URL
# and sends `vendor: soniox`. Omnio decides the end of each turn itself, so no
# turn_detection is sent. Soniox Omnio is an early access provider: the SDK
# runs it as an ephemeral session and adds the `agora-feature: avatar-actions`
# header to the start request. The model is passed only when SONIOX_MODEL is
# set, so the SDK default (omnio-v1) applies otherwise. The prompt and greeting
# live on the agent.

MAX_CHANNEL_NAME_BYTES = 64
MAX_RTC_UID = 2147483647


class Agent:
    """
    High-level wrapper for Agora Conversational AI Agent operations.

    Start ephemeral RTC sessions. The SDK signs the agent's RTC + RTM token and
    authenticates the REST calls from the App ID and App Certificate.
    """

    def __init__(self, client: Optional[AsyncAgora] = None):
        self.app_id = os.getenv("AGORA_APP_ID")
        self.app_certificate = os.getenv("AGORA_APP_CERTIFICATE")
        self.greeting = DEFAULT_GREETING

        if not self.app_id or not self.app_certificate:
            raise ValueError("AGORA_APP_ID and AGORA_APP_CERTIFICATE are required")

        self.soniox_api_key = os.getenv("SONIOX_API_KEY")
        if not self.soniox_api_key or not self.soniox_api_key.strip():
            raise ValueError("SONIOX_API_KEY is required")
        self.soniox_voice = (os.getenv("SONIOX_VOICE") or "").strip() or DEFAULT_VOICE
        self.soniox_model = (os.getenv("SONIOX_MODEL") or "").strip() or None

        # The default host is https://agents.api.agora.io. Tests inject a client
        # with a mocked HTTP transport.
        self.client = client or AsyncAgora(
            app_id=self.app_id,
            app_certificate=self.app_certificate,
        )

        # Track active sessions by session ID
        self._sessions: Dict[str, Any] = {}

    def configuration(self) -> AgoraAgent:
        """The Soniox Omnio speech-to-speech agent (no STT, LLM or TTS stages)."""
        mllm_options: Dict[str, Any] = {}
        if self.soniox_model:
            mllm_options["model"] = self.soniox_model
        mllm = SonioxOmnio(
            api_key=self.soniox_api_key,
            voice=self.soniox_voice,
            # Optional: Omnio answers in the caller's language. To keep the
            # whole call in one language, add single_language=True and/or
            # initial_language="en".
            **mllm_options,
        )
        return AgoraAgent(
            client=self.client,
            instructions=EMMA_PROMPT,
            greeting=self.greeting,
        ).with_mllm(mllm)

    async def start(
        self,
        channel_name: str,
        agent_uid: int,
        user_uid: int,
    ) -> Dict[str, Any]:
        """Start a Soniox Omnio speech-to-speech agent."""
        if not channel_name or not str(channel_name).strip():
            raise ValueError("channel_name is required and cannot be empty")
        if len(str(channel_name).encode("utf-8")) > MAX_CHANNEL_NAME_BYTES:
            raise ValueError(f"channel_name must be at most {MAX_CHANNEL_NAME_BYTES} bytes")
        if agent_uid <= 0:
            raise ValueError("agent_uid is required and cannot be empty")
        if user_uid <= 0:
            raise ValueError("user_uid is required and cannot be empty")
        if agent_uid > MAX_RTC_UID or user_uid > MAX_RTC_UID:
            raise ValueError(f"agent_uid and user_uid must be at most {MAX_RTC_UID}")

        # An ephemeral session runs this configuration once without saving it.
        session = self.configuration().create_async_session(
            channel=channel_name,
            agent_uid=str(agent_uid),
            remote_uids=[str(user_uid)],
            idle_timeout=30,
            max_duration=3600,  # hard stop after one hour (seconds)
            audio_scenario="chorus",  # web client → ultra-low-latency chorus profile
        )

        logger.info(
            "Starting Agora agent channel=%s agent_uid=%s user_uid=%s",
            channel_name,
            agent_uid,
            user_uid,
        )

        try:
            agent_id = await session.start()
        except Exception:
            logger.exception(
                "Failed to start Agora agent channel=%s agent_uid=%s user_uid=%s",
                channel_name,
                agent_uid,
                user_uid,
            )
            raise

        # Save session for later stop
        self._sessions[agent_id] = session

        logger.info(
            "Started Agora agent agent_id=%s channel=%s agent_uid=%s user_uid=%s",
            agent_id,
            channel_name,
            agent_uid,
            user_uid,
        )

        return {
            "agent_id": agent_id,
            "channel_name": channel_name,
            "status": "started",
        }

    async def stop(self, agent_id: str) -> None:
        """Stop a session. Succeeds if it has already ended or is already stopping.

        Uses the in-memory session when this process started it, else stops by
        session ID (for example after a restart). Early access sessions need no
        agora-feature header after start, so both paths call the ordinary
        POST /sessions/{id}:stop.
        """
        if not agent_id or not str(agent_id).strip():
            raise ValueError("agent_id is required and cannot be empty")

        session = self._sessions.pop(agent_id, None)
        try:
            if session:
                await session.stop()
            else:
                await self.client.stop_agent(agent_id)
        except Exception:
            if session:
                self._sessions[agent_id] = session
            logger.exception("Failed to stop Agora agent agent_id=%s", agent_id)
            raise

        logger.info("Stopped Agora agent agent_id=%s", agent_id)
