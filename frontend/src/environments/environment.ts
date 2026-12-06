const isDeployedHost =
  typeof window !== 'undefined' &&
  window.location.hostname !== 'localhost' &&
  window.location.hostname !== '127.0.0.1';

export const environment = {
  production: true,
  apiBaseUrl: isDeployedHost
    ? '/api/v1'
    : 'https://mowuzzuf-kucvidlznlej2.swedencentral.cloudapp.azure.com/api/v1',
  wsBaseUrl: 'wss://mowuzzuf-kucvidlznlej2.swedencentral.cloudapp.azure.com/ws'
};
