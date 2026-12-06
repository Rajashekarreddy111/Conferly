import apiClient, { cachedGet } from './apiClient';

export const teamsApi = {
  getTeams: async ({ q = '', section = 'ALL', academicYear = 'ALL', teamId = 'ALL' } = {}) => {
    try {
      const params = new URLSearchParams();
      if (q && q.trim()) params.append('q', q.trim());
      if (section && section !== 'ALL') params.append('section', section);
      if (academicYear && academicYear !== 'ALL') params.append('academicYear', academicYear);
      if (teamId && teamId !== 'ALL') params.append('teamId', teamId);
      const qs = params.toString();
      const cacheKey = `teams:list:${qs || 'all'}`;
      return await cachedGet(cacheKey, async () => {
        const response = await apiClient.get(`/teams${qs ? `?${qs}` : ''}`);
        return response.data || [];
      });
    } catch (err) {
      const msg = err.response?.data?.detail || err.message || 'Failed to fetch teams';
      throw new Error(msg);
    }
  },

  exportTeamsExcel: async ({
    section = 'ALL',
    academicYear = 'ALL',
    teamId = 'ALL',
    selectedRolls = [],
    q = '',
  } = {}) => {
    try {
      const response = await apiClient.post(
        '/teams/export-excel',
        {
          section: section !== 'ALL' ? section : null,
          academicYear: academicYear !== 'ALL' ? academicYear : null,
          teamId: teamId !== 'ALL' ? teamId : null,
          selectedRolls: Array.isArray(selectedRolls) ? selectedRolls : [],
          q: q && q.trim() ? q.trim() : null,
        },
        { responseType: 'blob', timeout: 60000 }
      );
      const disposition = response.headers?.['content-disposition'] || '';
      const fnMatch = disposition.match(/filename="?([^";]+)"?/i);
      const filename = fnMatch ? fnMatch[1] : 'team_student_details.xlsx';
      return { blob: response.data, filename };
    } catch (err) {
      let msg = err.response?.data?.detail || err.message || 'Failed to export Excel file';
      if (err.response?.data instanceof Blob) {
        try {
          const text = await err.response.data.text();
          const parsed = JSON.parse(text);
          if (parsed?.detail) msg = parsed.detail;
        } catch {
          // ignore blob parse error
        }
      }
      throw new Error(msg);
    }
  },

  findTeamByRoll: async (rollNumber) => {
    try {
      const params = rollNumber ? `?rollNumber=${encodeURIComponent(rollNumber.trim())}` : '';
      const response = await apiClient.get(`/teams/find${params}`);
      return response.data;
    } catch (err) {
      const msg = err.response?.data?.detail || err.message || 'Failed to look up team';
      throw new Error(msg);
    }
  },

  getTeamDetails: async (teamId) => {
    try {
      const response = await apiClient.get(`/teams/${encodeURIComponent(teamId)}`);
      return response.data;
    } catch (err) {
      const msg = err.response?.data?.detail || err.message || 'Failed to fetch team details';
      throw new Error(msg);
    }
  },

  previewExcelImport: async (teams, resolutions = []) => {
    try {
      const response = await apiClient.post('/teams/preview-excel', { teams, resolutions });
      return response.data;
    } catch (err) {
      const msg = err.response?.data?.detail || err.message || 'Failed to validate team mapping Excel';
      throw new Error(typeof msg === 'string' ? msg : JSON.stringify(msg));
    }
  },

  importTeams: async (teams, resolutions = []) => {
    try {
      const response = await apiClient.post(
        '/teams/import',
        { teams, resolutions },
        { timeout: 120000 }
      );
      return response.data;
    } catch (err) {
      const detail = err.response?.data?.detail;
      if (detail && typeof detail === 'object' && detail.conflicts) {
        const conflictErr = new Error(detail.message || 'Conflicts detected during team import.');
        conflictErr.conflicts = detail.conflicts;
        throw conflictErr;
      }
      const msg = detail || err.message || 'Failed to import team mappings';
      throw new Error(msg);
    }
  },

  updateTeam: async (teamId, payload) => {
    try {
      const response = await apiClient.put(`/teams/${encodeURIComponent(teamId)}`, payload);
      return response.data;
    } catch (err) {
      const detail = err.response?.data?.detail;
      if (detail && typeof detail === 'object' && detail.conflicts) {
        const conflictErr = new Error(detail.message || 'Conflicts detected.');
        conflictErr.conflicts = detail.conflicts;
        throw conflictErr;
      }
      throw new Error(detail || err.message || 'Failed to update team');
    }
  },

  deleteTeam: async (teamId) => {
    try {
      const response = await apiClient.delete(`/teams/${encodeURIComponent(teamId)}`);
      return response.data;
    } catch (err) {
      const msg = err.response?.data?.detail || err.message || 'Failed to delete team';
      throw new Error(msg);
    }
  },

  selectTeamConference: async (teamId, conferenceId) => {
    try {
      const response = await apiClient.post(`/teams/${encodeURIComponent(teamId)}/select-conference`, {
        conferenceId,
      });
      return response.data;
    } catch (err) {
      const msg = err.response?.data?.detail || err.message || 'Failed to select conference for team';
      throw new Error(msg);
    }
  },
};
