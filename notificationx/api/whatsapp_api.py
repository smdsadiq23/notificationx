# Copyright (c) 2026, CognitionX Logic India Private Limited and contributors
# For license information, please see license.txt

import frappe
import requests
import json
from typing import List, Optional, Union
from frappe.utils.password import get_decrypted_password


def send_whatsapp_template(
    to: str,
    template_name: str,
    language: str = "en",
    body_params: Optional[Union[List[str], List[dict]]] = None,
    button_params: Optional[List[str]] = None,
    header_params: Optional[List[dict]] = None,
) -> dict:
    """
    Generic WhatsApp Cloud API sender using Frappe's WhatsApp Settings.
    Supports both ordered and named body parameters.

    Args:
        to: Recipient WhatsApp number (e.g., "+91-9282109787" or "919282109787")
        template_name: Approved template name in Meta
        language: Language code (default: "en")
        body_params: 
            - List of strings for ordered templates: ["text1", "text2", ...]
            - OR list of dicts for named templates: [{"name": "style", "value": "Tshirt"}, ...]
        button_params: List of strings for button placeholders (e.g., document names or full URLs)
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
        error_msg = f"Invalid WhatsApp number: {to}"
        frappe.logger().error(f"WhatsApp send failed: {error_msg}")
        return {"success": False, "error": error_msg}

    # Load settings
    settings = frappe.get_single("WhatsApp Settings")
    if not settings.is_enabled:
        error_msg = "WhatsApp is disabled in settings"
        frappe.logger().error(f"WhatsApp send failed: {error_msg}")
        return {"success": False, "error": error_msg}

    # ✅ Get DECRYPTED token
    try:
        token = get_decrypted_password(
            doctype="WhatsApp Settings",
            name="WhatsApp Settings",
            fieldname="token",
            raise_exception=False
        )
        if not token:
            error_msg = "Decrypted WhatsApp token is empty"
            frappe.logger().error(f"WhatsApp send failed: {error_msg}")
            return {"success": False, "error": error_msg}
    except Exception as e:
        error_msg = f"Failed to decrypt WhatsApp token: {str(e)}"
        frappe.logger().error(f"WhatsApp send failed: {error_msg}")
        return {"success": False, "error": error_msg}

    # Validate phone_number_id
    phone_number_id = (getattr(settings, "phone_number_id", "") or "").strip()
    if not phone_number_id:
        error_msg = "WhatsApp phone number ID is missing"
        frappe.logger().error(f"WhatsApp send failed: {error_msg}")
        return {"success": False, "error": error_msg}

    # Build components
    components = []

    # Body - support both ordered and named parameters
    if body_params:
        if body_params and isinstance(body_params[0], dict):
            # Named parameters: [{"name": "...", "value": "..."}, ...]
            parameters = []
            for param in body_params:
                parameters.append({
                    "type": "text",
                    "text": cstr(param.get("value")) if param.get("value") is not None else "–",
                    "parameter_name": param["name"]
                })
            body_component = {
                "type": "body",
                "parameters": parameters
            }
        else:
            # Ordered parameters: ["value1", "value2", ...]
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

    # Button(s)
    if button_params:
        for idx, param in enumerate(button_params):
            components.append({
                "type": "button",
                "sub_type": "url",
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

    # Build URL
    api_base_url = (getattr(settings, "api_base_url", "") or "").strip()
    api_version = (getattr(settings, "api_version", "") or "").strip()
    url = f"{api_base_url}/{api_version}/{phone_number_id}/messages"

    # ✅ Use DECRYPTED token (not settings.token which is ********)
    headers = {
        "Authorization": f"Bearer {token}",  # ✅ CRITICAL FIX
        "Content-Type": "application/json"
    }

    # 🔍 LOG REQUEST (mask token for security)
    masked_token = token[:8] + "..." if len(token) > 8 else token
    frappe.logger().info(f"WhatsApp API Request:")
    frappe.logger().info(f"  URL: {url}")
    frappe.logger().info(f"  Headers: {{'Authorization': 'Bearer {masked_token}', 'Content-Type': 'application/json'}}")
    frappe.logger().info(f"  Payload: {json.dumps(payload, indent=2)}")

    # Send request
    try:
        resp = requests.post(
            url,
            headers=headers,
            json=payload,
            timeout=settings.timeout_seconds or 30
        )
        frappe.logger().info(f"WhatsApp API Response: {resp.status_code} {resp.text}")

        result = resp.json()
        if resp.status_code == 200 and result.get("messages"):
            msg_id = result["messages"][0]["id"]
            frappe.logger().info(f"WhatsApp message sent successfully. Message ID: {msg_id}")
            return {"success": True, "message_id": msg_id}
        else:
            error_msg = result.get("error", {}).get("message", "Unknown API error")
            frappe.logger().error(f"WhatsApp API error: {error_msg}")
            return {"success": False, "error": error_msg, "response": result}

    except Exception as e:
        frappe.log_error(
            title="WhatsApp API Exception",
            message=f"Failed to send to {wa_number}\nError: {str(e)}\nPayload: {json.dumps(payload, indent=2)}"
        )
        frappe.logger().error(f"WhatsApp send exception: {str(e)}")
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
    digits = "".join(filter(str.isdigit, str(number)))
    if len(digits) == 10 and not digits.startswith("91"):
        return "91" + digits
    elif digits.startswith("91") and len(digits) == 12:
        return digits
    elif len(digits) == 12 and digits.startswith("91"):
        return digits
    else:
        return digits