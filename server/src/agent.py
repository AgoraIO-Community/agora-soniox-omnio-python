"""
Agent

High-level API for managing Agora Conversational AI Agents.
"""
import logging
import os
import time
from typing import Any, Dict, Optional

from agora_agent import Area, AsyncAgora
from agora_agent.agentkit import Agent as AgoraAgent
from agora_agent import generate_convo_ai_token
from agora_agent.agentkit.preview import PreviewFeatures, create_preview_session_clients
from agora_agent.agentkit.vendors import SonioxOmnio

logger = logging.getLogger("uvicorn.error")

EMMA_PROMPT = """You are Emma, a friendly general voice assistant. You are running on Agora's Conversational AI Engine in speech-to-speech mode with Soniox Omnio: you hear the caller's audio and speak your reply directly, with no separate speech recognition, LLM, and text-to-speech pipeline.

Style: this is a voice conversation. Keep most replies to one to three sentences, with no lists or formatting. Be warm, clear and curious. Ask at most one question per turn. If you are not sure about something, say so instead of guessing.
"""

DEFAULT_GREETING = "Hi, I'm Emma. How can I help?"

DEFAULT_VOICE = "Emma"

# Soniox Omnio is configured with SonioxOmnio, which fills in the Soniox URL
# and sends `vendor: soniox`. Omnio decides the end of each turn itself, so no
# turn_detection is sent. The SDK routes every `vendor: soniox` MLLM through
# Agora's preview endpoint (agora-feature: avatar-actions); the model and URL
# play no part in routing. The model is passed only when SONIOX_MODEL is set,
# so the SDK default (omnio-v1) applies otherwise.


class Agent:
    """
    High-level wrapper for Agora Conversational AI Agent operations.
    
    Uses AgentSession for full lifecycle management (start/stop),
    which handles Token007 authentication automatically.
    """
    
    def __init__(self):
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

        self.client = AsyncAgora(
            area=Area.US,
            app_id=self.app_id,
            app_certificate=self.app_certificate,
        )

        # Track active sessions by agent_id
        self._sessions: Dict[str, Any] = {}

    async def start(
        self,
        channel_name: str,
        agent_uid: int,
        user_uid: int,
        output_audio_codec: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Start a Soniox Omnio speech-to-speech agent."""
        if not channel_name or not str(channel_name).strip():
            raise ValueError("channel_name is required and cannot be empty")
        if agent_uid <= 0:
            raise ValueError("agent_uid is required and cannot be empty")
        if user_uid <= 0:
            raise ValueError("user_uid is required and cannot be empty")

        mllm_options: Dict[str, Any] = {}
        if self.soniox_model:
            mllm_options["model"] = self.soniox_model
        mllm = SonioxOmnio(
            api_key=self.soniox_api_key,
            voice=self.soniox_voice,
            instructions=EMMA_PROMPT,
            greeting_message=self.greeting,
            **mllm_options,
        )

        parameters = {
            "data_channel": "rtm",
            "enable_error_message": True,
            "enable_metrics": True,
        }
        if isinstance(output_audio_codec, str) and output_audio_codec.strip():
            parameters["output_audio_codec"] = output_audio_codec.strip()

        # RTM delivers transcripts, agent state, metrics and errors to the browser.
        agora_agent = AgoraAgent(
            client=self.client,
            advanced_features={"enable_rtm": True},
            parameters=parameters,
        ).with_mllm(mllm)

        session = agora_agent.create_async_session(
            channel=channel_name,
            agent_uid=str(agent_uid),
            remote_uids=[str(user_uid)],
            enable_string_uid=False,
            idle_timeout=30,
            expires_in=3600,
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
        """Stop a running agent. Falls back to the stateless client path."""
        if not agent_id or not str(agent_id).strip():
            raise ValueError("agent_id is required and cannot be empty")

        session = self._sessions.pop(agent_id, None)
        if session:
            try:
                await session.stop()
                logger.info("Stopped Agora agent from active session agent_id=%s", agent_id)
                return
            except Exception:
                # Fall back to the stateless SDK path if the in-memory session is stale.
                logger.warning(
                    "Failed to stop Agora agent from active session; falling back to stop by ID through the Soniox Omnio preview route agent_id=%s",
                    agent_id,
                    exc_info=True,
                )

        # client.stop_agent() targets the production endpoint, which does not
        # know about preview agents. Stop by ID through the Soniox Omnio preview route.
        logger.info("Stopping Soniox Omnio preview agent by ID agent_id=%s", agent_id)
        agents, _ = create_preview_session_clients(self.client, [PreviewFeatures.SONIOX_OMNIO])
        token = generate_convo_ai_token(
            app_id=self.app_id,
            app_certificate=self.app_certificate,
            channel_name="stop",
            uid=0,
        )
        await agents.stop(
            self.app_id,
            agent_id,
            request_options={"additional_headers": {"Authorization": f"agora token={token}"}},
        )
