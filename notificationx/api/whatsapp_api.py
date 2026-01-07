# Copyright (c) 2026, CognitionX Logic India Private Limited and contributors
# For license information, please see license.txt

import frappe
import requests
import json
from typing import List, Optional


def send_whatsapp_template(
    to: str,
    template_name: str,
    language: str = "en",
    body_params: Optional[List[str]] = None,
    button_params: Optional[List[str]] = None,
    header_params: Optional[List[dict]] = None,
) -> dict:
    """
    Generic WhatsApp Cloud API sender using Frappe's WhatsApp Settings.

    Args:
        to: Recipient WhatsApp number (e.g., "+91-9282109787" or "919282109787")
        template_name: Approved template name in Meta
        language: Language code (default: "en")
        body_params: List of strings for body placeholders: ["text1", "text2", ...]
        button_params: List of strings for button placeholders (e.g., full URLs)
        header_params: List of dicts for header (e.g., [{"type": "text", "text": "Hi"}])

    Returns:
        {
            "success": True/False,
            "message_id": "wamid....",
            "error": "..." (if failed)
        }
    """
    from frappe.utils import cstr

    # Clean phone number
    wa_number = clean_whatsapp_number(to)
    if not wa_number:
        return {"success": False, "error": f"Invalid WhatsApp number: {to}"}

    # Load settings
    settings = frappe.get_single("WhatsApp Settings")
    if not settings.is_enabled:
        return {"success": False, "error": "WhatsApp is disabled in settings"}
    if not settings.token or not settings.phone_number_id:
        return {"success": False, "error": "WhatsApp token or phone number ID missing"}

    # Build components
    components = []

    # Body
    if body_params:
        body_component = {
            "type": "body",
            "parameters": [
                {"type": "text", "text": cstr(p) if p else "–"} for p in body_params
            ]
        }
        components.append(body_component)

    # Header (optional)
    if header_params:
        header_component = {
            "type": "header",
            "parameters": header_params
        }
        components.append(header_component)

    # Button(s) — assumes first button is index 0
    if button_params:
        for idx, param in enumerate(button_params):
            components.append({
                "type": "button",
                "sub_type": "url",  # You can extend to support "quick_reply" later
                "index": idx,
                "parameters": [{"type": "text", "text": cstr(param)}]
            })

    # Payload
    payload = {
        "messaging_product": "whatsapp",
        "to": wa_number,
        "type": "template",
        "template": {
            "name": template_name,
            "language": {"code": language},
            "components": components
        }
    }

    # Send request
    try:
        url = f"{settings.api_base_url.strip()}/{settings.api_version}/{settings.phone_number_id}/messages"
        resp = requests.post(
            url,
            headers={
                "Authorization": f"Bearer {settings.token}",
                "Content-Type": "application/json"
            },
            json=payload,
            timeout=settings.timeout_seconds or 30
        )
        result = resp.json()

        if resp.status_code == 200 and result.get("messages"):
            msg_id = result["messages"][0]["id"]
            return {"success": True, "message_id": msg_id}
        else:
            error_msg = result.get("error", {}).get("message", "Unknown API error")
            return {"success": False, "error": error_msg, "response": result}

    except Exception as e:
        frappe.log_error(
            title="WhatsApp API Exception",
            message=f"Failed to send to {wa_number}\nError: {str(e)}\nPayload: {json.dumps(payload, indent=2)}"
        )
        return {"success": False, "error": str(e)}


def clean_whatsapp_number(number: str) -> str:
    """
    Normalize WhatsApp number to E.164 format without '+' or formatting.
    Examples:
        "+91-9282109787" → "919282109787"
        "9282109787"     → "919282109787"
    """
    if not number:
        return ""
    # Keep only digits
    digits = "".join(filter(str.isdigit, str(number)))
    if len(digits) == 10 and not digits.startswith("91"):
        return "91" + digits
    elif digits.startswith("91") and len(digits) == 12:
        return digits
    elif len(digits) == 12 and digits.startswith("91"):
        return digits
    else:
        # Return as-is; let WhatsApp API reject if invalid
        return digits