from uuid import uuid4
import os
import json
import base64
import audioop
import asyncio
from quart import Quart, websocket
from google import genai
from google.genai import types
from dotenv import load_dotenv

load_dotenv()

app = Quart(__name__)

class GeminiTwilioBridge:
    def __init__(self):
        self.client = genai.Client(api_key=os.getenv("GEMINI_KEY"),http_options={"api_version": "v1alpha"})
        self.model_id = "gemini-2.5-flash-native-audio-latest"
        
        self.call_uuid = str(uuid4())
        self.stream_sid = None
        
        # System prompt - optimized for ordering
        self.system_instruction = """
        You are an order-taking AI assistant for a restaurant/food delivery service.
        Your ONLY job is to help customers place orders. Keep responses VERY short.
        
        When taking orders:
        1. Ask for items (from menu)
        2. Before confirming always ask if they want anything else
        3. Confirm order (with confimration always tell the total)
        4. Ask for delivery address
        5. Place order using place_order tool (also say that please wai while i place your order) and after placing confirm that it has been placed, and it would take 40 to 50 mins to make

        When asked for menu dont say every thing if the menu has more then 4 items ask for what category they would like and then tell that only
        
        If customer asks anything not related to ordering, politely redirect to ordering.
        Always respond in same language as customer.
        """
        # Minimal config for speed
        self.config = {
            "response_modalities": ["AUDIO"],

"enable_affective_dialog":False,     
            "thinking_config": {"thinking_budget": 1},  # Minimal thinking
            "systemInstruction": self.system_instruction,
            "tools": [{
                "function_declarations": [
                    {
                        "name": "place_order",
                        "description": "Place a food/drink order with items, quantities, and delivery address",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "items": {
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "properties": {
                                            "name": {"type": "string"},
                                            "quantity": {"type": "integer"},
                                            "special_instructions": {"type": "string"}
                                        },
                                        "required": ["name", "quantity"]
                                    }
                                },
                                "delivery_address": {
                                    "type": "string",
                                    "description": "Full delivery address"
                                },
                                "customer_phone": {
                                    "type": "string",
                                    "description": "Customer phone number for delivery"
                                },
                                "payment_method": {
                                    "type": "string",
                                    "enum": ["cash", "card", "mobile"]
                                }
                            },
                            "required": ["items", "delivery_address"]
                        }
                    },
                    {
                        "name": "get_menu",
                        "description": "Get current menu with prices and availability",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "category": {
                                    "type": "string",
                                    "enum": ["all", "food", "drinks", "desserts"]
                                }
                            }
                        }
                    },
                    {
                        "name": "check_order_status",
                        "description": "Check status of an existing order",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "order_id": {
                                    "type": "string",
                                    "description": "Order reference number"
                                }
                            },
                            "required": ["order_id"]
                        }
                    }
                ]
            }]
        }
    
    def _call_api(self, function_name, parameters):
        """Simple API call templates - implement your actual API here"""
        # TEMPLATE - Replace with your actual API calls
        
        if function_name == "place_order":
            # Your order placement API call here
            order_response = {
                "order_id": "ORD_" + str(uuid4())[:8],
                "status": "confirmed",
                "estimated_delivery": "30 minutes",
                "total_amount": 0,  # Calculate from items
                "message": "Order placed successfully!"
            }
            return order_response
            
        elif function_name == "get_menu":
            # Your menu API call here
            return {
                "menu": [
                    {"name": "Pizza", "price": 12.99, "available": True},
                    {"name": "Burger", "price": 8.99, "available": True},
                    {"name": "Pasta", "price": 10.99, "available": True},
                    {"name": "Coke", "price": 1.99, "available": True}
                ]
            }
            
        elif function_name == "check_order_status":
            # Your status API call here
            return {
                "order_id": parameters.get("order_id"),
                "status": "preparing",
                "estimated_time": "20 minutes"
            }
        
        return {"error": "Function not implemented"}
    
    async def twilio_audio_stream(self):
        """Handle incoming Twilio audio"""
        while True:
            try:
                message = await websocket.receive()
                data = json.loads(message)
                
                if data.get("event") == "start":
                    self.stream_sid = data["start"]["streamSid"]
                elif data.get("event") == "media":
                    # Decode and convert audio
                    audio_b64 = data["media"]["payload"]
                    mulaw_bytes = base64.b64decode(audio_b64)
                    pcm_bytes = audioop.ulaw2lin(mulaw_bytes, 2)
                    pcm_16k, _ = audioop.ratecv(pcm_bytes, 2, 1, 8000, 16000, None)
                    yield pcm_16k
                elif data.get("event") == "stop":
                    break
            except:
                break
    
    def convert_audio_to_twilio_format(self, audio_data: bytes) -> str:
        """Convert audio for Twilio"""
        pcm_8k, _ = audioop.ratecv(audio_data, 2, 1, 24000, 8000, None)
        mulaw_data = audioop.lin2ulaw(pcm_8k, 2)
        return base64.b64encode(mulaw_data).decode("utf-8")
    
    async def gemini_session(self):
        """Main Gemini session"""
        async with self.client.aio.live.connect(model=self.model_id, config=self.config) as session:
            try:
                async for response in session.start_stream(
                    stream=self.twilio_audio_stream(),
                    mime_type="audio/pcm;rate=16000"
                ):
                    # Handle tool calls
                    if response.tool_call:
                        func_resps = []
                        for fc in response.tool_call.function_calls:
                            # Call your API
                            resp = self._call_api(fc.name, fc.args)
                            
                            # Create response
                            func_resp = types.FunctionResponse(
                                id=fc.id,
                                name=fc.name,
                                response=resp
                            )
                            func_resps.append(func_resp)
                        
                        # Send response back
                        if func_resps:
                            await session.send_tool_response(function_responses=func_resps)
                    
                    # Handle audio response
                    if response.data:
                        # Send to Twilio
                        if self.stream_sid:
                            b64_audio = self.convert_audio_to_twilio_format(response.data)
                            await websocket.send(json.dumps({
                                "event": "media",
                                "streamSid": self.stream_sid,
                                "media": {"payload": b64_audio}
                            }))
                    
                    # Optional: Print transcriptions for debugging
                    if response.server_content:
                        if response.server_content.input_transcription:
                            print("User:", response.server_content.input_transcription.text[:50] + "...")
                        
                        if response.server_content.output_transcription:
                            print("Bot:", response.server_content.output_transcription.text[:50] + "...")
                            
            finally:
                await websocket.close(code=200)

@app.websocket('/')
async def media_stream():
    """WebSocket endpoint"""
    bridge = GeminiTwilioBridge()
    await bridge.gemini_session()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=3059, debug=False)  # debug=False for production
