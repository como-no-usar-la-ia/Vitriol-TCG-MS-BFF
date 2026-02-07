/**
 * WebSocket Client with Automatic Reconnection and Exponential Backoff.
 *
 * This example demonstrates how to implement a robust WebSocket client
 * that automatically reconnects with exponential backoff when the
 * connection is lost.
 *
 * Usage:
 *   node websocket_client.js <token> [url]
 *
 * Example:
 *   node websocket_client.js __REDACTADO_ACCESS_TOKEN__...
 *   node websocket_client.js $TOKEN ws://localhost:8000/ws
 *   npm install ws
 */

const WebSocket = require('ws');
const EventEmitter = require('events');

// Configuration
const DEFAULT_URL = 'ws://localhost:8000/ws';
const RECONNECT_DELAY_MIN = 1000; // Initial delay in ms
const RECONNECT_DELAY_MAX = 60000; // Maximum delay in ms
const RECONNECT_BACKOFF_FACTOR = 1.5; // Exponential backoff multiplier
const PING_INTERVAL = 30000; // Send ping every 30s
const PING_TIMEOUT = 10000; // Wait for pong response
const MESSAGE_QUEUE_SIZE = 1000; // Maximum messages to buffer


class WebSocketClient extends EventEmitter {
    /**
     * Create a WebSocket client with automatic reconnection.
     *
     * @param {string} url - WebSocket URL
     * @param {string} token - JWT authentication token
     * @param {Object} options - Configuration options
     */
    constructor(url, token, options = {}) {
        super();

        this.url = url.includes('?token=') ? url : `${url}?token=${token}`;
        this.reconnectDelayMin = options.reconnectDelayMin || RECONNECT_DELAY_MIN;
        this.reconnectDelayMax = options.reconnectDelayMax || RECONNECT_DELAY_MAX;
        this.backoffFactor = options.backoffFactor || RECONNECT_BACKOFF_FACTOR;

        // Connection state
        this.ws = null;
        this.connected = false;
        this.shouldReconnect = true;
        this.currentDelay = this.reconnectDelayMin;
        this.reconnectTimeout = null;
        this.pingInterval = null;

        // Message handlers map
        this.handlers = new Map();

        // Outgoing message queue
        this.messageQueue = [];

        // Bind methods
        this._onOpen = this._onOpen.bind(this);
        this._onMessage = this._onMessage.bind(this);
        this._onClose = this._onClose.bind(this);
        this._onError = this._onError.bind(this);
    }

    /**
     * Register a message handler.
     *
     * @param {string} messageType - Type of message to handle
     * @param {Function} handler - Callback function(data)
     */
    on(messageType, handler) {
        if (!this.handlers.has(messageType)) {
            this.handlers.set(messageType, []);
        }
        this.handlers.get(messageType).push(handler);
        return this;
    }

    /**
     * Connect to WebSocket server with automatic reconnection.
     */
    connect() {
        this.shouldReconnect = true;
        this._connectImpl();
    }

    /**
     * Internal connection implementation.
     * @private
     */
    _connectImpl() {
        if (!this.shouldReconnect) return;

        console.log(`Connecting to ${this.url.split('?')[0]}...`);

        try {
            this.ws = new WebSocket(this.url);

            this.ws.on('open', this._onOpen);
            this.ws.on('message', this._onMessage);
            this.ws.on('close', this._onClose);
            this.ws.on('error', this._onError);
        } catch (error) {
            console.error(`Connection error: ${error.message}`);
            this._scheduleReconnect();
        }
    }

    /**
     * Handle connection open.
     * @private
     */
    _onOpen() {
        console.log('✅ Connected!');
        this.connected = true;
        this.currentDelay = this.reconnectDelayMin; // Reset delay

        // Start ping interval
        this._startPing();

        // Emit connection event
        this._emit('connected', {});

        // Send queued messages
        this._sendQueuedMessages();
    }

    /**
     * Handle incoming message.
     * @private
     */
    _onMessage(data) {
        try {
            const message = JSON.parse(data);
            const msgType = message.type;
            const payload = message.data || {};

            console.log(`📨 Received: ${msgType}`);

            // Handle special message types
            if (msgType === 'ping') {
                // Respond to server ping with pong
                this.send('pong', { timestamp: payload.timestamp });
            } else if (msgType === 'pong') {
                // Server pong response
                console.log('🏓 Pong received');
            } else if (msgType === 'error') {
                console.error(`❌ Server error: ${payload.message || 'Unknown error'}`);
            } else {
                // Emit to registered handlers
                this._emit(msgType, payload);
            }
        } catch (error) {
            console.error(`Failed to parse message: ${error.message}`);
        }
    }

    /**
     * Handle connection close.
     * @private
     */
    _onClose(code, reason) {
        console.log(`❌ Connection closed: ${reason || 'No reason'} (code: ${code})`);
        this.connected = false;
        this.ws = null;

        // Stop ping interval
        this._stopPing();

        // Emit disconnection event
        this._emit('disconnected', {});

        // Schedule reconnection
        if (this.shouldReconnect) {
            this._scheduleReconnect();
        }
    }

    /**
     * Handle connection error.
     * @private
     */
    _onError(error) {
        console.error(`WebSocket error: ${error.message || error}`);
    }

    /**
     * Schedule reconnection with exponential backoff.
     * @private
     */
    _scheduleReconnect() {
        if (!this.shouldReconnect) return;

        const delaySeconds = this.currentDelay / 1000;
        console.log(
            `Reconnecting in ${delaySeconds.toFixed(1)} seconds... ` +
            `(max delay: ${this.reconnectDelayMax / 1000}s)`
        );

        this.reconnectTimeout = setTimeout(() => {
            this._connectImpl();

            // Increase delay for next attempt
            this.currentDelay = Math.min(
                this.currentDelay * this.backoffFactor,
                this.reconnectDelayMax
            );
        }, this.currentDelay);
    }

    /**
     * Disconnect from server and stop reconnection.
     */
    disconnect() {
        console.log('Disconnecting...');
        this.shouldReconnect = false;

        // Clear reconnect timeout
        if (this.reconnectTimeout) {
            clearTimeout(this.reconnectTimeout);
            this.reconnectTimeout = null;
        }

        // Stop ping interval
        this._stopPing();

        // Close WebSocket
        if (this.ws) {
            this.ws.close();
            this.ws = null;
        }

        this.connected = false;
    }

    /**
     * Send a message to the server.
     *
     * @param {string} messageType - Type of message to send
     * @param {Object} data - Message data
     * @returns {boolean} True if sent, false if queued
     */
    send(messageType, data = {}) {
        const message = JSON.stringify({
            type: messageType,
            data: data
        });

        if (this.connected && this.ws && this.ws.readyState === WebSocket.OPEN) {
            try {
                this.ws.send(message);
                return true;
            } catch (error) {
                console.error(`Failed to send message: ${error.message}`);
                // Queue for retry
                this._queueMessage(message);
                return false;
            }
        } else {
            // Queue message for when connected
            this._queueMessage(message);
            return false;
        }
    }

    /**
     * Queue a message to send later.
     * @private
     */
    _queueMessage(message) {
        if (this.messageQueue.length >= MESSAGE_QUEUE_SIZE) {
            console.warn('Message queue full, dropping oldest message');
            this.messageQueue.shift();
        }
        this.messageQueue.push(message);
    }

    /**
     * Send all queued messages.
     * @private
     */
    _sendQueuedMessages() {
        while (this.messageQueue.length > 0) {
            const message = this.messageQueue.shift();
            try {
                this.ws.send(message);
                console.log(`📤 Sent queued message`);
            } catch (error) {
                console.error(`Failed to send queued message: ${error.message}`);
                // Re-queue and stop
                this.messageQueue.unshift(message);
                break;
            }
        }
    }

    /**
     * Emit event to registered handlers.
     * @private
     */
    _emit(eventType, data) {
        // Call EventEmitter emit (for general listeners)
        this.emit(eventType, data);

        // Call registered handlers
        const handlers = this.handlers.get(eventType);
        if (handlers) {
            handlers.forEach(handler => {
                try {
                    handler(data);
                } catch (error) {
                    console.error(`Error in ${eventType} handler:`, error);
                }
            });
        }
    }

    /**
     * Start periodic ping messages.
     * @private
     */
    _startPing() {
        this._stopPing();
        this.pingInterval = setInterval(() => {
            if (this.connected) {
                this.send('ping', { timestamp: Date.now() });
            }
        }, PING_INTERVAL);
    }

    /**
     * Stop periodic ping messages.
     * @private
     */
    _stopPing() {
        if (this.pingInterval) {
            clearInterval(this.pingInterval);
            this.pingInterval = null;
        }
    }

    /**
     * Get connection state.
     * @returns {Object} Connection state info
     */
    getState() {
        return {
            connected: this.connected,
            shouldReconnect: this.shouldReconnect,
            currentDelay: this.currentDelay,
            queuedMessages: this.messageQueue.length
        };
    }
}


// ================================================================================
// Example Usage
// ================================================================================

function main() {
    const args = process.argv.slice(2);
    const token = args[0];
    const url = args[1] || DEFAULT_URL;

    if (!token) {
        console.error('Usage: node websocket_client.js <token> [url]');
        process.exit(1);
    }

    // Create client
    const client = new WebSocketClient(url, token);

    // Register message handlers
    client.on('connected', (data) => {
        console.log('🎉 Connected to server!');
    });

    client.on('welcome', (data) => {
        console.log(`👋 Welcome! User ID: ${data.user_id}`);
        console.log(`   Message: ${data.message || ''}`);
    });

    client.on('inventory_update', (data) => {
        console.log('📦 Inventory updated:');
        for (const [key, value] of Object.entries(data)) {
            console.log(`   ${key}: ${value}`);
        }
    });

    client.on('location_update', (data) => {
        console.log('📍 Location updated:');
        for (const [key, value] of Object.entries(data)) {
            console.log(`   ${key}: ${value}`);
        }
    });

    client.on('subscribed', (data) => {
        console.log(`✅ Subscribed to: ${data.topic}`);
    });

    client.on('unsubscribed', (data) => {
        console.log(`❌ Unsubscribed from: ${data.topic}`);
    });

    client.on('disconnected', (data) => {
        console.log('🔌 Disconnected from server');
    });

    // Start connection
    client.connect();

    // Subscribe to topics after a __REDACTADO_INTERNAL_API_SECRET__ delay
    setTimeout(() => {
        client.send('subscribe', { topic: 'inventory' });
        client.send('subscribe', { topic: 'locations' });
    }, 1000);

    console.log('\n🎮 Client running. Press Ctrl+C to disconnect.\n');

    // Handle shutdown
    process.on('SIGINT', () => {
        console.log('\n🛑 Shutting down...');
        client.disconnect();
        process.exit(0);
    });
}

// Run if executed directly
if (require.main === module) {
    main();
}

module.exports = WebSocketClient;
