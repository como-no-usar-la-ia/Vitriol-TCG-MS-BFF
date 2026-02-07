# WebSocket Client Examples

Examples of WebSocket clients with automatic reconnection and exponential backoff.

## Features

- **Automatic reconnection** with exponential backoff
- **Message queuing** for offline messages
- **Ping/pong** keep-alive mechanism
- **Event-based** message handling
- **Configurable** reconnection parameters

## Configuration

| Parameter | Default | Description |
|-----------|---------|-------------|
| `reconnect_delay_min` | 1s | Initial reconnection delay |
| `reconnect_delay_max` | 60s | Maximum reconnection delay |
| `backoff_factor` | 1.5 | Exponential backoff multiplier |
| `ping_interval` | 30s | Ping send interval |
| `ping_timeout` | 10s | Wait for pong response |
| `message_queue_size` | 1000 | Max queued messages |

## Python Example

### Installation

```bash
pip install websockets
```

### Usage

```bash
# Basic usage
python websocket_client.py <your_jwt_token>

# Custom URL
python websocket_client.py <your_jwt_token> ws://localhost:8000/ws
```

### Code Example

```python
import asyncio
from websocket_client import WebSocketClient

async def main():
    # Create client
    client = WebSocketClient("ws://localhost:8000/ws", "your_token")

    # Register handlers
    @client.on("inventory_update")
    async def on_inventory_update(data):
        print(f"Inventory updated: {data}")

    # Connect
    await client.connect()

    # Send messages
    await client.send("subscribe", {"topic": "inventory"})

    # Keep running
    await asyncio.Event().wait()

asyncio.run(main())
```

## JavaScript Example

### Installation

```bash
npm install ws
```

### Usage

```bash
# Basic usage
node websocket_client.js <your_jwt_token>

# Custom URL
node websocket_client.js <your_jwt_token> ws://localhost:8000/ws
```

### Code Example

```javascript
const WebSocketClient = require('./websocket_client.js');

// Create client
const client = new WebSocketClient('ws://localhost:8000/ws', 'your_token');

// Register handlers
client.on('inventory_update', (data) => {
    console.log('Inventory updated:', data);
});

// Connect
client.connect();

// Send messages
client.send('subscribe', { topic: 'inventory' });
```

## Reconnection Behavior

The client automatically reconnects with exponential backoff:

```
Attempt 1: 1s delay
Attempt 2: 1.5s delay
Attempt 3: 2.25s delay
Attempt 4: 3.375s delay
...
Attempt N: 60s delay (max)
```

## Message Types

### Server → Client

| Type | Description |
|------|-------------|
| `connected` | Connection established |
| `welcome` | Welcome message |
| `ping` | Heartbeat ping (respond with `pong`) |
| `subscribed` | Subscription confirmed |
| `unsubscribed` | Unsubscription confirmed |
| `inventory_update` | Inventory changed |
| `location_update` | Location changed |
| `error` | Error message |

### Client → Server

| Type | Description |
|------|-------------|
| `subscribe` | Subscribe to topic (data: `{topic: string}`) |
| `unsubscribe` | Unsubscribe from topic (data: `{topic: string}`) |
| `broadcast` | Broadcast to other clients (data: `{type, data}`) |
| `pong` | Response to server ping |

## Browser Example

```html
<!DOCTYPE html>
<html>
<head>
    <title>BFF WebSocket Example</title>
</head>
<body>
    <h1>BFF WebSocket Client</h1>
    <div id="status">Disconnected</div>
    <div id="messages"></div>

    <script>
        const token = 'your_jwt_token';
        const url = `ws://localhost:8000/ws?token=${token}`;

        const ws = new WebSocket(url);
        const messages = document.getElementById('messages');
        const status = document.getElementById('status');

        ws.onopen = () => {
            status.textContent = 'Connected';
            ws.send(JSON.stringify({
                type: 'subscribe',
                data: { topic: 'inventory' }
            }));
        };

        ws.onmessage = (event) => {
            const data = JSON.parse(event.data);
            const div = document.createElement('div');
            div.textContent = `${data.type}: ${JSON.stringify(data.data || {})}`;
            messages.appendChild(div);
        };

        ws.onclose = () => {
            status.textContent = 'Disconnected';
            // Reconnect after 5 seconds
            setTimeout(() => location.reload(), 5000);
        };

        ws.onerror = (error) => {
            console.error('WebSocket error:', error);
        };
    </script>
</body>
</html>
```
