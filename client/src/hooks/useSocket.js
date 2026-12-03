import { useEffect, useRef } from 'react';
import { io } from 'socket.io-client';

const SOCKET_URL = import.meta.env.VITE_SOCKET_URL || '/';

export function useSocket({ room, ticketNumber, handlers = {} }) {
  const socketRef = useRef(null);
  const handlersRef = useRef(handlers);
  handlersRef.current = handlers;

  useEffect(() => {
    const socket = io(SOCKET_URL, {
      transports: ['websocket', 'polling'],
    });
    socketRef.current = socket;

    socket.on('connect', () => {
      if (room === 'monitor') {
        socket.emit('join:monitor');
      }
      if (ticketNumber) {
        socket.emit('join:ticket', ticketNumber);
      }
    });

    const events = ['queue:created', 'ticket:called', 'ticket:status_changed', 'monitor:update'];
    for (const eventName of events) {
      socket.on(eventName, (payload) => {
        if (typeof handlersRef.current[eventName] === 'function') {
          handlersRef.current[eventName](payload);
        }
      });
    }

    return () => {
      if (ticketNumber) {
        socket.emit('leave:ticket', ticketNumber);
      }
      socket.disconnect();
    };
  }, [room, ticketNumber]);

  return socketRef;
}
