#!/bin/bash
# Stock News Monitor - Docker Start Script
# This script starts the bot in Docker and shows the logs

set -e  # Exit on error

echo "🚀 Starting Stock News Monitor with Docker..."
echo ""

# Check if .env file exists
if [ ! -f .env ]; then
    echo "❌ Error: .env file not found!"
    echo ""
    echo "Please create .env file with your credentials:"
    echo "  cp .env.example .env"
    echo "  nano .env  # Add your TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID"
    echo ""
    exit 1
fi

# Check if Docker is running
if ! docker info > /dev/null 2>&1; then
    echo "❌ Error: Docker is not running!"
    echo "Please start Docker and try again."
    exit 1
fi

# Create data directory if it doesn't exist
mkdir -p data/models

# Start the container in detached mode
echo "📦 Building and starting container..."
docker-compose up -d --build

# Wait a moment for container to start
sleep 2

# Check if container is running
if docker-compose ps | grep -q "Up"; then
    echo ""
    echo "✅ Stock News Monitor started successfully!"
    echo ""
    echo "📊 Container status:"
    docker-compose ps
    echo ""
    echo "📜 Showing logs (Ctrl+C to exit, container will keep running):"
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo ""
    echo "💡 To stop: docker-compose down"
    echo ""

    # Follow logs
    docker-compose logs -f
else
    echo ""
    echo "❌ Error: Container failed to start!"
    echo ""
    echo "📜 Showing logs for troubleshooting:"
    docker-compose logs
    exit 1
fi
