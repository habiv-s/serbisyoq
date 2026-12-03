let ioInstance = null;

export function initSocketService(io) {
  ioInstance = io;

  io.on('connection', (socket) => {
    socket.on('join:monitor', () => {
      socket.join('monitor:lobby');
    });

    socket.on('join:ticket', (queueNumber) => {
      if (typeof queueNumber === 'string' && queueNumber.trim()) {
        socket.join(`ticket:${queueNumber.trim().toUpperCase()}`);
      }
    });

    socket.on('leave:ticket', (queueNumber) => {
      if (typeof queueNumber === 'string' && queueNumber.trim()) {
        socket.leave(`ticket:${queueNumber.trim().toUpperCase()}`);
      }
    });
  });
}

export function emitMonitorUpdate(monitorSnapshot) {
  if (!ioInstance) return;
  ioInstance.to('monitor:lobby').emit('monitor:update', monitorSnapshot);
  ioInstance.emit('monitor:update', monitorSnapshot);
}

export function emitQueueCreated(ticket, monitorSnapshot) {
  if (!ioInstance) return;
  ioInstance.emit('queue:created', { ticket });
  ioInstance.to('monitor:lobby').emit('monitor:update', monitorSnapshot);
}

export function emitTicketCalled({ ticket, counter, staffName, message, monitorSnapshot }) {
  if (!ioInstance) return;
  const payload = {
    queueNumber: ticket.queue_number,
    counter: counter.label,
    counterNumber: counter.counter_number,
    staff: staffName || 'PESO Officer',
    message: message || `It is your turn! Please proceed to ${counter.label}.`,
    ticket,
  };

  ioInstance.to(`ticket:${ticket.queue_number}`).emit('ticket:called', payload);
  ioInstance.to('monitor:lobby').emit('ticket:called', payload);
  ioInstance.to('monitor:lobby').emit('monitor:update', monitorSnapshot);
  ioInstance.emit('ticket:status_changed', { ticket });
}

export function emitTicketStatusChanged(ticket, monitorSnapshot) {
  if (!ioInstance) return;
  ioInstance.to(`ticket:${ticket.queue_number}`).emit('ticket:status_changed', { ticket });
  ioInstance.emit('ticket:status_changed', { ticket });
  if (monitorSnapshot) {
    ioInstance.to('monitor:lobby').emit('monitor:update', monitorSnapshot);
  }
}
