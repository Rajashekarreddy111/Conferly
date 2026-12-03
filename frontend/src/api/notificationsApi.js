import apiClient, { cachedGet } from './apiClient';

export const notificationsApi = {
  getDeadlineNotifications: async (user) => {
    try {
      return await cachedGet(
        'notifications:deadlines',
        async () => {
          const response = await apiClient.get('/notifications/deadlines');
          return response.data || [];
        },
        45000
      );
    } catch (err) {
      const msg = err.response?.data?.detail || err.message || 'Failed to fetch deadline notifications';
      throw new Error(msg);
    }
  },
};
