importScripts('https://www.gstatic.com/firebasejs/8.10.1/firebase-app.js');
importScripts('https://www.gstatic.com/firebasejs/8.10.1/firebase-messaging.js');

self.addEventListener('install', (event) => {
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(self.clients.claim());
});

const firebaseConfig = {
  apiKey: "AIzaSyB2A4rwvaWhjpHx8lm-O7O9hXwiyYwKLqc",
  authDomain: "academicalert-4d02f.firebaseapp.com",
  projectId: "academicalert-4d02f",
  storageBucket: "academicalert-4d02f.firebasestorage.app",
  messagingSenderId: "716364830842",
  appId: "1:716364830842:web:e2353f19cf7463ef52c3c3"
};

firebase.initializeApp(firebaseConfig);
const messaging = firebase.messaging();

// For Firebase v8, use setBackgroundMessageHandler
messaging.setBackgroundMessageHandler(function (payload) {
  console.log('[firebase-messaging-sw.js] Received background message ', payload);

  const notificationTitle = payload.notification?.title || payload.data?.title || 'New Message';
  const notificationOptions = {
    body: payload.notification?.body || payload.data?.body || 'You have a new alert.',
    icon: '/static/favicon.ico',
    tag: 'chat-message',
    renotify: true,
    requireInteraction: true, // Keep notification on screen until user interacts
    data: {
      url: '/alumni/inbox/'
    }
  };

  return self.registration.showNotification(notificationTitle, notificationOptions);
});

// Handle notification click
self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const urlToOpen = event.notification.data.url;

  event.waitUntil(
    clients.matchAll({ type: 'window', includeUncontrolled: true }).then((windowClients) => {
      for (let i = 0; i < windowClients.length; i++) {
        const client = windowClients[i];
        if (client.url === urlToOpen && 'focus' in client) {
          return client.focus();
        }
      }
      if (clients.openWindow) {
        return clients.openWindow(urlToOpen);
      }
    })
  );
});
