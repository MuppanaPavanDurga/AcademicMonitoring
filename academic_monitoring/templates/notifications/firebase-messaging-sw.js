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

messaging.onBackgroundMessage((payload) => {
  console.log('[firebase-messaging-sw.js] Received background message ', payload);
  const notificationTitle = payload.notification.title;
  const notificationOptions = {
    body: payload.notification.body,
    icon: '/static/favicon.ico' // Update with actual icon if available
  };

  self.registration.showNotification(notificationTitle, notificationOptions);
});
