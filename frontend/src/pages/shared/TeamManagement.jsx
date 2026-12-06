import React, { useState, useEffect, useCallback } from 'react';
import {
  UsersRound,
  UploadCloud,
  FileSpreadsheet,
  Search,
  CheckCircle2,
  AlertTriangle,
  AlertCircle,
  Eye,
  Edit2,
  Trash2,
  FileText,
  ExternalLink,
  CalendarDays,
  Loader2,
  Download,
  RefreshCw,
  Clock,
  ShieldAlert,
  X,
  Plus,
} from 'lucide-react';
import { DashboardLayout } from '../../components/layout/DashboardLayout';
import { Badge } from '../../components/common/Badge';
import { Modal } from '../../components/common/Modal';
import { ConfirmModal } from '../../components/common/ConfirmModal';
import { LoadingSpinner } from '../../components/common/LoadingSpinner';
import { EmptyState } from '../../components/common/EmptyState';
import { teamsApi } from '../../api/teamsApi';
import { sectionsApi } from '../../api/sectionsApi';
import { resolveFileUrl } from '../../api/apiClient';
import { downloadTemplate, parseTeamMappingExcel } from '../../utils/excelUtils';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { formatDate, formatDateTime } from '../../utils/dateUtils';

export const TeamManagement = () => {
  const { user } = useAuth();
  const toast = useToast();
  const userRole = (user?.role || '').toLowerCase();
  const isStaff = userRole === 'admin' || userRole === 'coordinator' || userRole === 'mentor';

  // Single unified page with two tabs: 'manage' | 'find'
  const [activeTab, setActiveTab] = useState(isStaff ? 'manage' : 'find');

  // Manage Teams State
  const [teams, setTeams] = useState([]);
  const [sections, setSections] = useState([]);
  const [academicYears, setAcademicYears] = useState([]);
  const [loadingTeams, setLoadingTeams] = useState(isStaff);
  const [searchTerm, setSearchTerm] = useState('');
  const [filterSection, setFilterSection] = useState('ALL');
  const [filterYear, setFilterYear] = useState('ALL');
  const [filterTeam, setFilterTeam] = useState('ALL');
  const [selectedRolls, setSelectedRolls] = useState([]);
  const [exportingExcel, setExportingExcel] = useState(false);

  // Excel Upload & Preview State
  const [selectedFileName, setSelectedFileName] = useState('');
  const [parsingExcel, setParsingExcel] = useState(false);
  const [importing, setImporting] = useState(false);
  const [parseErrors, setParseErrors] = useState([]);
  const [previewData, setPreviewData] = useState(null); // { valid, errors, conflicts, previewTeams }
  const [parsedPayloadTeams, setParsedPayloadTeams] = useState([]);
  const [conflictChoices, setConflictChoices] = useState({}); // teamName -> { chosenPaperId, chosenConferenceApps }

  // Team Details / Edit / Delete Modals
  const [detailModal, setDetailModal] = useState({ isOpen: false, loading: false, team: null });
  const [editModal, setEditModal] = useState({
    isOpen: false,
    teamId: '',
    serialNumber: '',
    teamName: '',
    rollNumbersText: '',
    saving: false,
    error: '',
  });
  const [deleteModal, setDeleteModal] = useState({ isOpen: false, team: null, isLoading: false });

  // Find Your Team State
  const [rollSearchInput, setRollSearchInput] = useState(user?.rollNumber || '');
  const [findingTeam, setFindingTeam] = useState(false);
  const [findResult, setFindResult] = useState(null); // { found, team, message }
  const [findError, setFindError] = useState('');

  const loadTeamsData = useCallback(async () => {
    if (!isStaff) return;
    setLoadingTeams(true);
    try {
      const [teamRows, secRows, yearRows] = await Promise.all([
        teamsApi.getTeams(),
        sectionsApi.getSections(),
        sectionsApi.getAcademicYears().catch(() => []),
      ]);
      setTeams(teamRows || []);
      setSections(secRows || []);
      setAcademicYears(yearRows || []);
    } catch (err) {
      toast.error(err.message || 'Failed to load teams.');
    } finally {
      setLoadingTeams(false);
    }
  }, [isStaff]);

  useEffect(() => {
    if (isStaff) {
      loadTeamsData();
    } else {
      setActiveTab('find');
    }
  }, [isStaff, loadTeamsData]);

  // Auto-load student's own team when Find Your Team opens
  const executeRollSearch = useCallback(async (targetRoll) => {
    const clean = String(targetRoll || '').trim();
    if (!clean) {
      setFindError('Please enter a student roll number.');
      return;
    }
    setFindingTeam(true);
    setFindError('');
    try {
      const res = await teamsApi.findTeamByRoll(clean);
      setFindResult(res);
    } catch (err) {
      setFindResult(null);
      setFindError(err.message || 'Failed to look up team.');
    } finally {
      setFindingTeam(false);
    }
  }, []);

  useEffect(() => {
    if (!isStaff && user?.rollNumber) {
      setRollSearchInput(user.rollNumber);
      executeRollSearch(user.rollNumber);
    }
  }, [isStaff, user?.rollNumber, executeRollSearch]);

  // Excel File Parsing + Backend Validation & Conflict Detection
  const handleExcelFileChange = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setSelectedFileName(file.name);
    setParsingExcel(true);
    setParseErrors([]);
    setPreviewData(null);
    setParsedPayloadTeams([]);
    setConflictChoices({});

    try {
      const parsed = await parseTeamMappingExcel(file);
      if (parsed.errors && parsed.errors.length > 0 && parsed.teams.length === 0) {
        setParseErrors(parsed.errors);
        setParsingExcel(false);
        return;
      }

      const backendPreview = await teamsApi.previewExcelImport(parsed.teams);
      const combinedErrors = [...(parsed.errors || []), ...(backendPreview.errors || [])];
      setParseErrors(combinedErrors);
      setParsedPayloadTeams(parsed.teams);
      setPreviewData({
        ...backendPreview,
        valid: combinedErrors.length === 0 && backendPreview.valid,
      });

      // Pre-initialize conflict choices cleanly
      if (backendPreview.conflicts && backendPreview.conflicts.length > 0) {
        const initChoices = {};
        for (const c of backendPreview.conflicts) {
          if (!initChoices[c.teamName]) {
            initChoices[c.teamName] = { teamName: c.teamName, chosenPaperId: null, chosenConferenceApps: {} };
          }
          if (c.type === 'base_paper' && c.options?.[0]) {
            initChoices[c.teamName].chosenPaperId = c.options[0].paperId;
          }
          if (c.type === 'application' && c.options?.[0]) {
            initChoices[c.teamName].chosenConferenceApps[c.conferenceId] = c.options[0].id;
          }
        }
        setConflictChoices(initChoices);
      }
    } catch (err) {
      setParseErrors([err.message || 'Failed to inspect Excel file.']);
    } finally {
      setParsingExcel(false);
      e.target.value = '';
    }
  };

  const handleConfirmImport = async () => {
    if (!parsedPayloadTeams.length || parseErrors.length > 0) return;
    setImporting(true);
    try {
      const resolutions = Object.values(conflictChoices);
      const res = await teamsApi.importTeams(parsedPayloadTeams, resolutions);
      toast.success(res.message || 'Team mappings imported successfully!');
      setSelectedFileName('');
      setPreviewData(null);
      setParsedPayloadTeams([]);
      setParseErrors([]);
      setConflictChoices({});
      loadTeamsData();
    } catch (err) {
      if (err.conflicts && err.conflicts.length > 0) {
        setPreviewData((prev) => ({ ...(prev || {}), conflicts: err.conflicts, hasConflicts: true }));
        toast.error('Please resolve the conflicting existing submissions below before importing.');
      } else {
        toast.error(err.message || 'Team import failed.');
      }
    } finally {
      setImporting(false);
    }
  };

  const handleResetUpload = () => {
    setSelectedFileName('');
    setParseErrors([]);
    setPreviewData(null);
    setParsedPayloadTeams([]);
    setConflictChoices({});
  };

  const handleOpenDetails = async (teamRow) => {
    setDetailModal({ isOpen: true, loading: true, team: null });
    try {
      const details = await teamsApi.getTeamDetails(teamRow.teamId);
      setDetailModal({ isOpen: true, loading: false, team: details });
    } catch (err) {
      toast.error(err.message || 'Failed to load team details.');
      setDetailModal({ isOpen: false, loading: false, team: null });
    }
  };

  const handleOpenEditTeam = (teamRow) => {
    setEditModal({
      isOpen: true,
      teamId: teamRow.teamId,
      serialNumber: teamRow.serialNumber || '',
      teamName: teamRow.teamName || '',
      rollNumbersText: (teamRow.memberRolls || []).join(', '),
      saving: false,
      error: '',
    });
  };

  const handleSaveEditTeam = async (e) => {
    e.preventDefault();
    const rolls = editModal.rollNumbersText
      .split(/[\r\n,;|]+|\s+/)
      .map((r) => r.trim().toUpperCase())
      .filter(Boolean);

    if (!editModal.teamName.trim()) {
      setEditModal((prev) => ({ ...prev, error: 'Team Name is required.' }));
      return;
    }
    if (rolls.length === 0) {
      setEditModal((prev) => ({ ...prev, error: 'Enter at least one Roll Number.' }));
      return;
    }

    setEditModal((prev) => ({ ...prev, saving: true, error: '' }));
    try {
      await teamsApi.updateTeam(editModal.teamId, {
        serialNumber: editModal.serialNumber.trim(),
        teamName: editModal.teamName.trim(),
        rollNumbers: rolls,
      });
      toast.success(`Team "${editModal.teamName.trim()}" updated successfully.`);
      setEditModal({ isOpen: false, teamId: '', serialNumber: '', teamName: '', rollNumbersText: '', saving: false, error: '' });
      loadTeamsData();
    } catch (err) {
      setEditModal((prev) => ({ ...prev, saving: false, error: err.message || 'Failed to update team.' }));
    }
  };

  const handleConfirmDeleteTeam = async () => {
    if (!deleteModal.team) return;
    setDeleteModal((prev) => ({ ...prev, isLoading: true }));
    try {
      const res = await teamsApi.deleteTeam(deleteModal.team.teamId);
      toast.success(res.message || 'Team mapping removed.');
      setDeleteModal({ isOpen: false, team: null, isLoading: false });
      loadTeamsData();
    } catch (err) {
      toast.error(err.message || 'Failed to remove team.');
      setDeleteModal((prev) => ({ ...prev, isLoading: false }));
    }
  };

  const academicYearOptions = Array.from(
    new Set([
      ...(academicYears || []).map((y) => y.year).filter(Boolean),
      ...teams.flatMap((t) => [
        ...(t.academicYears || []),
        t.academicYear,
        ...(t.members || []).map((m) => m.academicYear),
      ]).filter(Boolean),
    ])
  ).sort();

  const getFilteredMembersForTeam = (team) => {
    const members = team.members || [];
    return members.filter((m) => {
      if (filterSection !== 'ALL' && (m.section || '') !== filterSection) {
        return false;
      }
      if (filterYear !== 'ALL' && (m.academicYear || '') !== filterYear) {
        return false;
      }
      return true;
    });
  };

  const filteredTeams = teams.filter((t) => {
    if (filterSection !== 'ALL') {
      const hasSec =
        (t.sections || []).includes(filterSection) ||
        t.section === filterSection ||
        (t.members || []).some((m) => (m.section || '') === filterSection);
      if (!hasSec) return false;
    }
    if (filterYear !== 'ALL') {
      const hasYear =
        (t.academicYears || []).includes(filterYear) ||
        t.academicYear === filterYear ||
        (t.members || []).some((m) => (m.academicYear || '') === filterYear);
      if (!hasYear) return false;
    }
    if (filterTeam !== 'ALL' && t.teamId !== filterTeam) {
      return false;
    }
    if (searchTerm.trim()) {
      const q = searchTerm.trim().toLowerCase();
      const matchName = String(t.teamName || '').toLowerCase().includes(q);
      const matchSerial = String(t.serialNumber || '').toLowerCase().includes(q);
      const matchRoll = (t.memberRolls || []).some((r) => r.toLowerCase().includes(q));
      const matchTitle = String(t.paperTitle || '').toLowerCase().includes(q);
      const matchMember = (t.members || []).some(
        (m) =>
          String(m.name || '').toLowerCase().includes(q) ||
          String(m.studentMentor || '').toLowerCase().includes(q) ||
          String(m.proposedTitle || '').toLowerCase().includes(q)
      );
      if (!matchName && !matchSerial && !matchRoll && !matchTitle && !matchMember) return false;
    }
    return true;
  });

  const visibleMemberRolls = Array.from(
    new Set(
      filteredTeams.flatMap((t) => {
        const visibleMembers = getFilteredMembersForTeam(t);
        if (visibleMembers.length > 0) {
          return visibleMembers.map((m) => m.rollNumber).filter(Boolean);
        }
        return filterSection === 'ALL' && filterYear === 'ALL'
          ? (t.memberRolls || []).filter(Boolean)
          : [];
      })
    )
  );

  const selectedSet = new Set(selectedRolls);
  const allVisibleSelected =
    visibleMemberRolls.length > 0 && visibleMemberRolls.every((r) => selectedSet.has(r));

  const toggleRollSelection = (rollNumber) => {
    const clean = String(rollNumber || '').trim().toUpperCase();
    if (!clean) return;
    setSelectedRolls((prev) =>
      prev.includes(clean) ? prev.filter((r) => r !== clean) : [...prev, clean]
    );
  };

  const handleToggleSelectAllVisible = () => {
    if (visibleMemberRolls.length === 0) return;
    if (allVisibleSelected) {
      const visSet = new Set(visibleMemberRolls);
      setSelectedRolls((prev) => prev.filter((r) => !visSet.has(r)));
    } else {
      setSelectedRolls((prev) => Array.from(new Set([...prev, ...visibleMemberRolls])));
    }
  };

  const handleClearFiltersAndSelection = () => {
    setSearchTerm('');
    setFilterSection('ALL');
    setFilterYear('ALL');
    setFilterTeam('ALL');
    setSelectedRolls([]);
  };

  const handleDownloadExcel = async () => {
    setExportingExcel(true);
    try {
      const { blob, filename } = await teamsApi.exportTeamsExcel({
        section: filterSection,
        academicYear: filterYear,
        teamId: filterTeam,
        selectedRolls,
        q: searchTerm,
      });
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = filename || 'Team_Student_Details.xlsx';
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      window.URL.revokeObjectURL(url);
      toast.success(`Downloaded ${filename || 'Team_Student_Details.xlsx'}`);
    } catch (err) {
      toast.error(err.message || 'Failed to download filtered Excel file.');
    } finally {
      setExportingExcel(false);
    }
  };

  const renderTeamInfoView = (teamData) => {
    if (!teamData) return null;
    const tr = teamData.tracking || {};
    const pay = tr.paymentDetails || {};
    const bp = teamData.basePaper;

    return (
      <div className="space-y-5">
        {/* Identity Header */}
        <div className="p-5 rounded-2xl bg-gradient-to-r from-cerulean-950/50 via-jet-900 to-jet-900 border border-cerulean-500/30 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="px-2.5 py-0.5 rounded-lg bg-jet-800 border border-jet-600 text-xs font-mono text-slate-300">
                S.No #{teamData.serialNumber || '—'}
              </span>
              <span className="px-2.5 py-0.5 rounded-lg bg-cerulean-950/70 border border-cerulean-500/40 text-xs font-mono text-cerulean-300">
                {teamData.teamId}
              </span>
              {teamData.section && (
                <span className="px-2.5 py-0.5 rounded-lg bg-purple-950/50 border border-purple-500/30 text-xs font-semibold text-purple-300">
                  Section {teamData.section}
                </span>
              )}
            </div>
            <h3 className="text-xl sm:text-2xl font-extrabold text-white mt-2">
              Team {teamData.teamName}
            </h3>
            <p className="text-xs text-slate-400 mt-0.5">
              Roll Numbers: <span className="font-mono text-slate-200">{(teamData.memberRolls || []).join(', ')}</span>
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Badge status={tr.submissionStatus || 'Not Started'} />
            {tr.approvalStatus && tr.approvalStatus !== 'Pending' && (
              <Badge status={tr.approvalStatus} />
            )}
          </div>
        </div>

        {/* Team Members List */}
        <div className="p-4 sm:p-5 rounded-2xl bg-jet-900 border border-jet-700/60 space-y-3">
          <h4 className="text-xs font-bold uppercase tracking-wider text-slate-400">
            Team Members ({(teamData.members || []).length})
          </h4>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {(teamData.members || []).map((m) => (
              <div
                key={m.rollNumber}
                className="p-3.5 rounded-xl bg-jet-950/80 border border-jet-700/60 flex items-center justify-between gap-3"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="font-mono font-bold text-cerulean-400 text-xs sm:text-sm">
                      {m.rollNumber}
                    </span>
                    {m.section && (
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-jet-800 text-slate-300 border border-jet-700">
                        {m.section}
                      </span>
                    )}
                  </div>
                  <p className="text-xs sm:text-sm font-semibold text-white truncate mt-0.5">
                    {m.name || 'Student'}
                  </p>
                  {m.email && <p className="text-[11px] text-slate-400 truncate">{m.email}</p>}
                  {(m.studentMentor || m.proposedTitle || m.payslipLink) && (
                    <div className="mt-1.5 space-y-0.5 text-[11px] text-slate-300">
                      {m.studentMentor && (
                        <p className="truncate">
                          <span className="text-slate-500">Mentor:</span> {m.studentMentor}
                        </p>
                      )}
                      {m.proposedTitle && (
                        <p className="truncate">
                          <span className="text-slate-500">Proposed Title:</span> {m.proposedTitle}
                        </p>
                      )}
                      {m.payslipLink && (
                        <a
                          href={m.payslipLink}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 text-cerulean-400 hover:underline font-medium mr-3"
                        >
                          <ExternalLink className="w-3 h-3" />
                          Payslip Link
                        </a>
                      )}
                      {m.paperLink && (
                        <a
                          href={m.paperLink}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 text-emerald-400 hover:underline font-medium"
                        >
                          <ExternalLink className="w-3 h-3" />
                          Paper Link
                        </a>
                      )}
                    </div>
                  )}
                </div>
                <Badge status={m.registered ? (m.status || 'Active') : 'Pending'} />
              </div>
            ))}
          </div>
        </div>

        {/* Shared Base Paper & Selected Conference */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="p-5 rounded-2xl bg-jet-900 border border-jet-700/60 space-y-3">
            <div className="flex items-center justify-between">
              <h4 className="text-xs font-bold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                <FileText className="w-4 h-4 text-cerulean-400" />
                Shared Base Paper
              </h4>
              {bp?.paperId && (
                <span className="text-[11px] font-mono text-cerulean-300 bg-jet-800 px-2 py-0.5 rounded border border-jet-600">
                  {bp.paperId}
                </span>
              )}
            </div>
            {bp ? (
              <div className="space-y-3">
                <p className="text-sm font-bold text-white leading-snug">{bp.title}</p>
                {bp.uploadedByRoll && (
                  <p className="text-[11px] text-slate-400">
                    Uploaded by <span className="text-slate-200 font-medium">{bp.uploadedByName || bp.uploadedByRoll}</span>{' '}
                    (<span className="font-mono">{bp.uploadedByRoll}</span>)
                  </p>
                )}
                {bp.pdfUrl && (
                  <a
                    href={resolveFileUrl(bp.pdfUrl)}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl bg-cerulean-600/20 hover:bg-cerulean-600/30 text-cerulean-300 border border-cerulean-500/40 text-xs font-semibold transition-all"
                  >
                    <FileText className="w-4 h-4" />
                    <span>{bp.pdfFileName || 'Open Base Paper PDF'}</span>
                    <ExternalLink className="w-3.5 h-3.5" />
                  </a>
                )}
              </div>
            ) : (
              <p className="text-xs text-slate-400 italic py-2">
                No base paper uploaded for this team yet. Either team member can upload it from the Base Paper page.
              </p>
            )}
          </div>

          <div className="p-5 rounded-2xl bg-jet-900 border border-jet-700/60 space-y-3">
            <h4 className="text-xs font-bold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
              <CalendarDays className="w-4 h-4 text-emerald-400" />
              Conference Information & Proofs
            </h4>
            {tr.conferenceName && (
              <div className="p-3 rounded-xl bg-jet-950/80 border border-jet-700/60">
                <span className="text-[10px] uppercase font-bold text-emerald-400 block">
                  Selected Target Conference
                </span>
                <p className="text-sm font-bold text-white mt-0.5">{tr.conferenceName}</p>
                {tr.conferenceFullName && (
                  <p className="text-xs text-slate-400 line-clamp-1">{tr.conferenceFullName}</p>
                )}
              </div>
            )}
            {(teamData.conferences || []).length > 0 ? (
              <div className="space-y-2">
                {teamData.conferences.map((c) => (
                  <div
                    key={c.id || c.conferenceId}
                    className="p-3 rounded-xl bg-jet-950/60 border border-jet-700/60 flex items-center justify-between gap-2 text-xs"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="font-bold text-white">{c.conferenceShortName}</span>
                        <Badge status={c.status || 'Applied'} />
                      </div>
                      <p className="text-[11px] text-slate-400 mt-0.5">
                        Applied by <span className="font-mono text-slate-300">{c.appliedByRoll}</span> • {formatDate(c.appliedAt)}
                      </p>
                    </div>
                    {c.screenshotProof && (
                      <a
                        href={resolveFileUrl(c.screenshotProof)}
                        target="_blank"
                        rel="noreferrer"
                        className="px-2.5 py-1 rounded-lg bg-jet-800 hover:bg-jet-750 text-cerulean-300 border border-jet-600 font-semibold shrink-0 inline-flex items-center gap-1"
                      >
                        <Eye className="w-3.5 h-3.5" />
                        Proof
                      </a>
                    )}
                  </div>
                ))}
              </div>
            ) : (
              !tr.conferenceName && (
                <p className="text-xs text-slate-400 italic py-2">
                  No conference selected or submitted yet for this team.
                </p>
              )
            )}
          </div>
        </div>

        {/* Tracking Statuses, Payment & History (Staff Only — Hidden in Student Login) */}
        {isStaff && (
        <div className="p-5 rounded-2xl bg-jet-900 border border-jet-700/60 space-y-4">
          <div className="flex items-center justify-between">
            <h4 className="text-xs font-bold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
              <FileText className="w-4 h-4 text-cerulean-400" />
              Team Paper Tracking Status
            </h4>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
            <div className="p-3 rounded-xl bg-jet-950 border border-jet-700/60">
              <span className="text-[10px] text-slate-400 uppercase block">Submission</span>
              <span className="text-xs font-bold text-white mt-1 block">{tr.submissionStatus || 'Not Started'}</span>
            </div>
            <div className="p-3 rounded-xl bg-jet-950 border border-jet-700/60">
              <span className="text-[10px] text-slate-400 uppercase block">Review</span>
              <span className="text-xs font-bold text-cerulean-300 mt-1 block">{tr.reviewStatus || 'Pending'}</span>
            </div>
            <div className="p-3 rounded-xl bg-jet-950 border border-jet-700/60">
              <span className="text-[10px] text-slate-400 uppercase block">Approval</span>
              <span className="text-xs font-bold text-emerald-300 mt-1 block">{tr.approvalStatus || 'Pending'}</span>
            </div>
            <div className="p-3 rounded-xl bg-jet-950 border border-jet-700/60">
              <span className="text-[10px] text-slate-400 uppercase block">Publication</span>
              <span className="text-xs font-bold text-purple-300 mt-1 block">{tr.publicationStatus || 'Not Published'}</span>
            </div>
            <div className="p-3 rounded-xl bg-jet-950 border border-jet-700/60">
              <span className="text-[10px] text-slate-400 uppercase block">Payment</span>
              <span className="text-xs font-bold text-amber-300 mt-1 block">
                {pay.status || 'Unpaid'} {pay.amount ? `(${pay.amount})` : ''}
              </span>
            </div>
          </div>

          {(tr.history || []).length > 0 && (
            <div className="pt-3 border-t border-jet-800 space-y-2">
              <h5 className="text-[11px] font-bold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                <Clock className="w-3.5 h-3.5" />
                Tracking History ({tr.history.length})
              </h5>
              <div className="space-y-2 max-h-48 overflow-y-auto pr-1">
                {[...(tr.history || [])].reverse().map((h, i) => (
                  <div
                    key={i}
                    className="p-2.5 rounded-xl bg-jet-950/70 border border-jet-800 text-xs flex flex-col sm:flex-row sm:items-center justify-between gap-1"
                  >
                    <div>
                      <span className="font-semibold text-white">{h.action}</span>
                      {h.status && (
                        <span className="ml-2 text-[10px] px-1.5 py-0.5 rounded bg-jet-800 text-cerulean-300 border border-jet-700">
                          {h.status}
                        </span>
                      )}
                      {h.remarks && <p className="text-[11px] text-slate-400 mt-0.5">{h.remarks}</p>}
                    </div>
                    <div className="text-[10px] text-slate-500 font-mono shrink-0 text-right">
                      <div>{h.updatedByName} ({h.updatedByRole})</div>
                      <div>{formatDateTime(h.updatedAt)}</div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
        )}
      </div>
    );
  };

  return (
    <DashboardLayout
      title="Team Management"
      subtitle={
        isStaff
          ? 'Upload team mapping spreadsheets, resolve existing data conflicts, and view team-level details'
          : 'Look up your assigned team, teammates, shared base paper, and conference submissions'
      }
    >
      <div className="space-y-6">
        {/* Unified Two-Tab Bar */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="inline-flex p-1 rounded-2xl bg-jet-900 border border-jet-700/70">
            {isStaff && (
              <button
                type="button"
                onClick={() => setActiveTab('manage')}
                className={`px-4 py-2 rounded-xl text-xs sm:text-sm font-semibold transition-all flex items-center gap-2 ${
                  activeTab === 'manage'
                    ? 'bg-cerulean-600 text-white shadow-glow-cerulean/30'
                    : 'text-slate-400 hover:text-white'
                }`}
              >
                <UsersRound className="w-4 h-4" />
                Manage Teams ({teams.length})
              </button>
            )}
            <button
              type="button"
              onClick={() => setActiveTab('find')}
              className={`px-4 py-2 rounded-xl text-xs sm:text-sm font-semibold transition-all flex items-center gap-2 ${
                activeTab === 'find'
                  ? 'bg-cerulean-600 text-white shadow-glow-cerulean/30'
                  : 'text-slate-400 hover:text-white'
              }`}
            >
              <Search className="w-4 h-4" />
              Find Your Team
            </button>
          </div>

          {isStaff && activeTab === 'manage' && (
            <button
              type="button"
              onClick={loadTeamsData}
              disabled={loadingTeams}
              className="px-3.5 py-2 rounded-xl bg-jet-900 hover:bg-jet-800 text-slate-300 hover:text-white border border-jet-700 text-xs font-semibold flex items-center gap-2 disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loadingTeams ? 'animate-spin' : ''}`} />
              Refresh
            </button>
          )}
        </div>

        {/* TAB 1: MANAGE TEAMS (Admin & Coordinator only) */}
        {activeTab === 'manage' && isStaff && (
          <div className="space-y-6">
            {/* Excel Upload Section */}
            <div className="p-5 sm:p-6 rounded-2xl bg-jet-900 border border-jet-700/60 shadow-card-dark space-y-4">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div>
                  <h3 className="text-base font-bold text-white flex items-center gap-2">
                    <FileSpreadsheet className="w-5 h-5 text-emerald-400" />
                    Team Mapping Excel Upload
                  </h3>
                  <p className="text-xs text-slate-400 mt-0.5">
                    Supports merged cells (<span className="font-mono text-slate-300">S.No | Team no | RollNumber</span>) as well as comma/line-separated roll numbers. Leading zeros are preserved.
                  </p>
                </div>

                <button
                  type="button"
                  onClick={() => downloadTemplate('teamMapping')}
                  className="px-3.5 py-2 rounded-xl bg-jet-800 hover:bg-jet-750 text-cerulean-300 border border-jet-600 text-xs font-semibold flex items-center gap-2 self-start sm:self-auto"
                >
                  <Download className="w-3.5 h-3.5" />
                  Download Sample Template
                </button>
              </div>

              <label className="flex flex-col items-center justify-center p-6 border-2 border-dashed border-jet-600 hover:border-cerulean-500 rounded-2xl bg-jet-950/50 cursor-pointer transition-all">
                {parsingExcel ? (
                  <>
                    <Loader2 className="w-8 h-8 text-cerulean-400 animate-spin mb-2" />
                    <span className="text-xs font-semibold text-white">Parsing &amp; validating spreadsheet...</span>
                  </>
                ) : (
                  <>
                    <UploadCloud className="w-8 h-8 text-emerald-400 mb-2" />
                    <span className="text-xs sm:text-sm font-semibold text-white">
                      {selectedFileName ? `Selected: ${selectedFileName}` : 'Click to upload Team Mapping Excel (.xlsx, .xls, .csv)'}
                    </span>
                    <span className="text-[11px] text-slate-400 mt-1">
                      Columns: S.No / Serial Number, Team no / Team Name, RollNumber / Roll Numbers
                    </span>
                  </>
                )}
                <input
                  type="file"
                  accept=".xlsx,.xls,.csv"
                  onChange={handleExcelFileChange}
                  disabled={parsingExcel || importing}
                  className="hidden"
                />
              </label>

              {/* Validation Errors */}
              {parseErrors.length > 0 && (
                <div className="p-4 rounded-xl bg-neonrose-950/40 border border-neonrose-500/40 text-xs text-neonrose-200 space-y-1.5">
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-neonrose-300 flex items-center gap-1.5">
                      <AlertCircle className="w-4 h-4" />
                      Validation Errors Detected ({parseErrors.length})
                    </span>
                    <button type="button" onClick={handleResetUpload} className="text-slate-300 hover:text-white">
                      <X className="w-4 h-4" />
                    </button>
                  </div>
                  <ul className="list-disc list-inside space-y-1 text-neonrose-200/90">
                    {parseErrors.map((errMsg, i) => (
                      <li key={i}>{errMsg}</li>
                    ))}
                  </ul>
                </div>
              )}

              {/* Conflict Resolution UI */}
              {previewData?.conflicts && previewData.conflicts.length > 0 && (
                <div className="p-4 rounded-xl bg-amber-950/40 border border-amber-500/40 space-y-3">
                  <div className="flex items-center gap-2 text-amber-300 font-bold text-xs">
                    <ShieldAlert className="w-4 h-4 shrink-0" />
                    <span>
                      Submission Conflicts Detected ({previewData.conflicts.length}) — Choose which existing record to keep before importing
                    </span>
                  </div>

                  <div className="space-y-3">
                    {previewData.conflicts.map((conflict, idx) => (
                      <div key={idx} className="p-3.5 rounded-xl bg-jet-950 border border-amber-500/30 space-y-2 text-xs">
                        <p className="font-semibold text-white">{conflict.message}</p>
                        <div className="space-y-1.5">
                          {(conflict.options || []).map((opt) => {
                            const isPaper = conflict.type === 'base_paper';
                            const currentChoice = isPaper
                              ? conflictChoices[conflict.teamName]?.chosenPaperId === opt.paperId
                              : conflictChoices[conflict.teamName]?.chosenConferenceApps?.[conflict.conferenceId] === opt.id;
                            return (
                              <label
                                key={isPaper ? opt.paperId : opt.id}
                                className={`flex items-start gap-2.5 p-2.5 rounded-lg border cursor-pointer transition-colors ${
                                  currentChoice
                                    ? 'bg-cerulean-950/50 border-cerulean-500/50 text-white'
                                    : 'bg-jet-900 border-jet-700 text-slate-300 hover:border-jet-500'
                                }`}
                              >
                                <input
                                  type="radio"
                                  name={`conflict-${idx}`}
                                  checked={Boolean(currentChoice)}
                                  onChange={() => {
                                    setConflictChoices((prev) => {
                                      const existing = prev[conflict.teamName] || {
                                        teamName: conflict.teamName,
                                        chosenPaperId: null,
                                        chosenConferenceApps: {},
                                      };
                                      if (isPaper) {
                                        return { ...prev, [conflict.teamName]: { ...existing, chosenPaperId: opt.paperId } };
                                      }
                                      return {
                                        ...prev,
                                        [conflict.teamName]: {
                                          ...existing,
                                          chosenConferenceApps: {
                                            ...existing.chosenConferenceApps,
                                            [conflict.conferenceId]: opt.id,
                                          },
                                        },
                                      };
                                    });
                                  }}
                                  className="mt-0.5"
                                />
                                <div>
                                  {isPaper ? (
                                    <>
                                      <span className="font-semibold block">{opt.title}</span>
                                      <span className="text-[11px] text-slate-400">
                                        Paper ID: {opt.paperId} • Uploaded by {opt.studentName || opt.rollNumber} ({opt.rollNumber})
                                      </span>
                                    </>
                                  ) : (
                                    <>
                                      <span className="font-semibold block">
                                        Submitted by {opt.studentName || opt.rollNumber} ({opt.rollNumber})
                                      </span>
                                      <span className="text-[11px] text-slate-400">
                                        Applied at {opt.appliedAt} • Proof: {opt.proofFileName || 'screenshot'}
                                      </span>
                                    </>
                                  )}
                                </div>
                              </label>
                            );
                          })}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Preview Table & Confirm Import Button */}
              {previewData && previewData.previewTeams && previewData.previewTeams.length > 0 && (
                <div className="space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-emerald-300 flex items-center gap-1.5">
                      <CheckCircle2 className="w-4 h-4" />
                      Preview: {previewData.previewTeams.length} Team(s) Ready
                    </span>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        disabled={importing}
                        onClick={handleResetUpload}
                        className="px-3 py-1.5 rounded-xl bg-jet-800 hover:bg-jet-750 text-slate-300 border border-jet-600 text-xs font-semibold disabled:opacity-50"
                      >
                        Cancel
                      </button>
                      <button
                        type="button"
                        disabled={importing || parseErrors.length > 0}
                        onClick={handleConfirmImport}
                        className="px-4 py-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold flex items-center gap-1.5 shadow-lg disabled:opacity-50"
                      >
                        {importing ? (
                          <>
                            <Loader2 className="w-3.5 h-3.5 animate-spin" />
                            <span>Importing &amp; Migrating...</span>
                          </>
                        ) : (
                          <>
                            <CheckCircle2 className="w-3.5 h-3.5" />
                            <span>Confirm Import ({previewData.previewTeams.length} Teams)</span>
                          </>
                        )}
                      </button>
                    </div>
                  </div>

                  <div className="overflow-x-auto rounded-xl border border-jet-700/60 max-h-64">
                    <table className="w-full text-left text-xs">
                      <thead className="bg-jet-950 text-slate-400 uppercase text-[11px] border-b border-jet-700/60 sticky top-0">
                        <tr>
                          <th className="p-3">S.No</th>
                          <th className="p-3">Team Name</th>
                          <th className="p-3">Roll Numbers</th>
                          <th className="p-3">Matched Students &amp; Existing Data</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-jet-800 bg-jet-900/80">
                        {previewData.previewTeams.map((pt, idx) => (
                          <tr key={idx}>
                            <td className="p-3 font-mono text-slate-400">{pt.serialNumber}</td>
                            <td className="p-3 font-bold text-white">
                              {pt.teamName}
                              {pt.isUpdate && (
                                <span className="ml-2 text-[10px] px-1.5 py-0.5 rounded bg-cerulean-950 text-cerulean-300 border border-cerulean-500/30">
                                  Update
                                </span>
                              )}
                            </td>
                            <td className="p-3 font-mono text-cerulean-300">
                              {(pt.memberRolls || []).join(', ')}
                            </td>
                            <td className="p-3 text-slate-300">
                              <div className="flex flex-wrap gap-1">
                                {(pt.members || []).map((m) => (
                                  <span
                                    key={m.rollNumber}
                                    className={`text-[10px] px-2 py-0.5 rounded border ${
                                      m.registered
                                        ? 'bg-emerald-950/50 text-emerald-300 border-emerald-500/30'
                                        : 'bg-jet-800 text-slate-400 border-jet-600'
                                    }`}
                                  >
                                    {m.rollNumber}: {m.registered ? `${m.name} (${m.section})` : 'Unregistered'}
                                  </span>
                                ))}
                              </div>
                              {pt.existingPaperTitle && (
                                <p className="text-[11px] text-amber-300 mt-1">
                                  Migrates Paper: &ldquo;{pt.existingPaperTitle}&rdquo;
                                </p>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </div>

            {/* Teams Directory Table */}
            <div className="p-5 rounded-2xl bg-jet-900 border border-jet-700/60 shadow-card-dark space-y-4">
              <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
                <div className="relative flex-1 min-w-[220px] max-w-md">
                  <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
                  <input
                    type="text"
                    value={searchTerm}
                    onChange={(e) => setSearchTerm(e.target.value)}
                    placeholder="Search by Team Name, S.No, Roll, Mentor, or Title..."
                    className="w-full pl-10 pr-4 py-2 bg-jet-800 border border-jet-600 rounded-xl text-xs sm:text-sm text-white placeholder-slate-400 focus:outline-none focus:border-cerulean-500"
                  />
                </div>

                <div className="flex flex-wrap items-center gap-2.5">
                  <select
                    aria-label="Filter by Academic Year"
                    value={filterYear}
                    onChange={(e) => setFilterYear(e.target.value)}
                    className="px-3 py-2 bg-jet-800 border border-jet-600 rounded-xl text-xs text-slate-200 focus:outline-none focus:border-cerulean-500"
                  >
                    <option value="ALL">All Academic Years</option>
                    {academicYearOptions.map((yr) => (
                      <option key={yr} value={yr}>
                        {yr}
                      </option>
                    ))}
                  </select>

                  <select
                    aria-label="Filter by Section"
                    value={filterSection}
                    onChange={(e) => setFilterSection(e.target.value)}
                    className="px-3 py-2 bg-jet-800 border border-jet-600 rounded-xl text-xs text-slate-200 focus:outline-none focus:border-cerulean-500"
                  >
                    <option value="ALL">All Sections</option>
                    {sections.map((sec) => (
                      <option key={sec.id} value={sec.sectionName}>
                        Section {sec.sectionName}
                      </option>
                    ))}
                  </select>

                  <select
                    aria-label="Filter by Team"
                    value={filterTeam}
                    onChange={(e) => setFilterTeam(e.target.value)}
                    className="px-3 py-2 bg-jet-800 border border-jet-600 rounded-xl text-xs text-slate-200 focus:outline-none focus:border-cerulean-500 max-w-[180px]"
                  >
                    <option value="ALL">All Teams</option>
                    {teams.map((tm) => (
                      <option key={tm.teamId} value={tm.teamId}>
                        {tm.serialNumber ? `#${tm.serialNumber} ` : ''}{tm.teamName}
                      </option>
                    ))}
                  </select>

                  <button
                    type="button"
                    onClick={handleDownloadExcel}
                    disabled={exportingExcel || loadingTeams}
                    className="px-3.5 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 disabled:opacity-60 text-white text-xs font-bold inline-flex items-center gap-1.5 shadow-sm transition-colors cursor-pointer"
                  >
                    {exportingExcel ? (
                      <>
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                        Generating Excel...
                      </>
                    ) : (
                      <>
                        <Download className="w-3.5 h-3.5" />
                        Download Excel File
                      </>
                    )}
                  </button>
                </div>
              </div>

              {/* Selection & Active Filter Bar */}
              <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-xl bg-jet-950/70 border border-jet-800 text-xs">
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={handleToggleSelectAllVisible}
                    disabled={visibleMemberRolls.length === 0}
                    className="px-2.5 py-1 rounded-lg bg-jet-800 hover:bg-jet-750 disabled:opacity-50 text-slate-200 border border-jet-600 font-semibold transition-colors"
                  >
                    {allVisibleSelected
                      ? `Deselect All Visible (${visibleMemberRolls.length})`
                      : `Select All Visible (${visibleMemberRolls.length})`}
                  </button>
                  {selectedRolls.length > 0 && (
                    <span className="px-2.5 py-1 rounded-lg bg-cerulean-950/60 border border-cerulean-500/40 text-cerulean-300 font-semibold">
                      {selectedRolls.length} student{selectedRolls.length === 1 ? '' : 's'} selected for Excel export
                    </span>
                  )}
                  {(filterYear !== 'ALL' ||
                    filterSection !== 'ALL' ||
                    filterTeam !== 'ALL' ||
                    searchTerm.trim() !== '' ||
                    selectedRolls.length > 0) && (
                    <button
                      type="button"
                      onClick={handleClearFiltersAndSelection}
                      className="px-2.5 py-1 rounded-lg text-slate-400 hover:text-white hover:bg-jet-800 inline-flex items-center gap-1"
                    >
                      <X className="w-3 h-3" />
                      Reset Filters &amp; Selection
                    </button>
                  )}
                </div>
                <span className="text-[11px] text-slate-400">
                  Export scope:{' '}
                  <span className="text-slate-200 font-medium">
                    {selectedRolls.length > 0
                      ? `${selectedRolls.length} selected student${selectedRolls.length === 1 ? '' : 's'}`
                      : filterSection !== 'ALL' || filterYear !== 'ALL' || filterTeam !== 'ALL' || searchTerm.trim()
                        ? `${filteredTeams.length} filtered team${filteredTeams.length === 1 ? '' : 's'}`
                        : 'All mapped teams & students'}
                  </span>
                </span>
              </div>

              {loadingTeams ? (
                <LoadingSpinner text="Loading mapped teams..." />
              ) : filteredTeams.length === 0 ? (
                <EmptyState
                  title="No teams found"
                  description="No teams match the current filters, or upload a Team Mapping Excel file above."
                />
              ) : (
                <div className="overflow-x-auto rounded-xl border border-jet-700/60">
                  <table className="w-full text-left text-xs sm:text-sm">
                    <thead className="bg-jet-950 text-slate-400 text-[11px] uppercase tracking-wider border-b border-jet-700/60">
                      <tr>
                        <th className="py-3.5 px-4">S.No</th>
                        <th className="py-3.5 px-4">Team Name</th>
                        <th className="py-3.5 px-4">Team Members (Select for Export)</th>
                        <th className="py-3.5 px-4">Base Paper &amp; Conference</th>
                        <th className="py-3.5 px-4">Tracking Status</th>
                        <th className="py-3.5 px-4 text-right">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-jet-800">
                      {filteredTeams.map((team, idx) => {
                        const visibleMembers = getFilteredMembersForTeam(team);
                        const membersToDisplay =
                          visibleMembers.length > 0
                            ? visibleMembers
                            : (team.memberRolls || []).map((r) => ({ rollNumber: r }));
                        return (
                        <tr key={team.teamId} className="hover:bg-jet-850/50 transition-colors">
                          <td className="py-3.5 px-4 font-mono text-slate-400 align-top">
                            {team.serialNumber || idx + 1}
                          </td>
                          <td className="py-3.5 px-4 align-top">
                            <span className="font-bold text-white block">{team.teamName}</span>
                            {team.section && (
                              <span className="text-[11px] text-slate-400 block">Section {team.section}</span>
                            )}
                            {team.academicYear && (
                              <span className="text-[10px] text-slate-500 block">{team.academicYear}</span>
                            )}
                          </td>
                          <td className="py-3.5 px-4 align-top">
                            <div className="space-y-1.5">
                              {membersToDisplay.map((m) => {
                                const roll = m.rollNumber;
                                const isChecked = selectedSet.has(roll);
                                return (
                                  <label
                                    key={roll}
                                    className="flex items-start gap-2 cursor-pointer group"
                                  >
                                    <input
                                      type="checkbox"
                                      checked={isChecked}
                                      onChange={() => toggleRollSelection(roll)}
                                      className="mt-0.5 rounded border-jet-600 bg-jet-800 text-cerulean-500 focus:ring-cerulean-500"
                                    />
                                    <div className="min-w-0">
                                      <div className="flex flex-wrap items-center gap-1.5">
                                        <span className="font-mono font-semibold text-cerulean-400 group-hover:text-cerulean-300">
                                          {roll}
                                        </span>
                                        {m.name && (
                                          <span className="text-[11px] text-slate-300 truncate max-w-[160px]">
                                            {m.name}
                                          </span>
                                        )}
                                        {m.section && (
                                          <span className="text-[10px] px-1 py-0.2 rounded bg-jet-800 text-slate-400 border border-jet-700">
                                            {m.section}
                                          </span>
                                        )}
                                      </div>
                                      {(m.studentMentor || m.proposedTitle || m.payslipLink) && (
                                        <div className="flex flex-wrap items-center gap-2 text-[10px] text-slate-400 mt-0.5">
                                          {m.studentMentor && <span>Mentor: {m.studentMentor}</span>}
                                          {m.proposedTitle && (
                                            <span className="truncate max-w-[180px]" title={m.proposedTitle}>
                                              Proposed: {m.proposedTitle}
                                            </span>
                                          )}
                                          {m.payslipLink && (
                                            <a
                                              href={m.payslipLink}
                                              target="_blank"
                                              rel="noopener noreferrer"
                                              onClick={(e) => e.stopPropagation()}
                                              className="text-cerulean-400 hover:underline"
                                            >
                                              Payslip
                                            </a>
                                          )}
                                        </div>
                                      )}
                                    </div>
                                  </label>
                                );
                              })}
                            </div>
                          </td>
                          <td className="py-3.5 px-4 max-w-xs">
                            {team.paperTitle ? (
                              <span className="text-white font-medium line-clamp-1">{team.paperTitle}</span>
                            ) : (
                              <span className="text-slate-500 italic text-xs">No base paper yet</span>
                            )}
                            {team.conferenceName && (
                              <span className="text-[11px] text-emerald-400 block mt-0.5">
                                Conf: {team.conferenceName}
                              </span>
                            )}
                          </td>
                          <td className="py-3.5 px-4">
                            <Badge status={team.submissionStatus || 'Not Started'} />
                          </td>
                          <td className="py-3.5 px-4 text-right whitespace-nowrap">
                            <div className="inline-flex items-center gap-1.5">
                              <button
                                type="button"
                                onClick={() => handleOpenDetails(team)}
                                className="px-2.5 py-1.5 rounded-lg bg-cerulean-600/20 hover:bg-cerulean-600/30 text-cerulean-300 border border-cerulean-500/40 text-xs font-semibold inline-flex items-center gap-1"
                              >
                                <Eye className="w-3.5 h-3.5" />
                                View Details
                              </button>
                              <button
                                type="button"
                                onClick={() => handleOpenEditTeam(team)}
                                title="Edit Team Mapping"
                                className="p-1.5 rounded-lg bg-jet-800 hover:bg-jet-750 text-slate-300 hover:text-white border border-jet-600"
                              >
                                <Edit2 className="w-3.5 h-3.5" />
                              </button>
                              <button
                                type="button"
                                onClick={() => setDeleteModal({ isOpen: true, team, isLoading: false })}
                                title="Remove Team Mapping"
                                className="p-1.5 rounded-lg bg-neonrose-950/40 hover:bg-neonrose-950/70 text-neonrose-400 border border-neonrose-600/40"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            </div>
                          </td>
                        </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        )}

        {/* TAB 2: FIND YOUR TEAM (Student, Coordinator, Admin) */}
        {activeTab === 'find' && (
          <div className="space-y-6">
            <div className="p-5 rounded-2xl bg-jet-900 border border-jet-700/60 shadow-card-dark">
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  executeRollSearch(rollSearchInput);
                }}
                className="flex flex-col sm:flex-row items-center gap-3"
              >
                <div className="relative flex-1 w-full">
                  <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
                  <input
                    type="text"
                    value={rollSearchInput}
                    onChange={(e) => setRollSearchInput(e.target.value)}
                    placeholder="Enter student Roll Number (e.g. 24471A05FM)..."
                    className="w-full pl-10 pr-4 py-2.5 bg-jet-800 border border-jet-600 rounded-xl text-sm text-white placeholder-slate-400 font-mono uppercase focus:outline-none focus:border-cerulean-500"
                  />
                </div>
                <button
                  type="submit"
                  disabled={findingTeam}
                  className="w-full sm:w-auto px-5 py-2.5 rounded-xl bg-cerulean-600 hover:bg-cerulean-500 text-white text-xs sm:text-sm font-semibold flex items-center justify-center gap-2 disabled:opacity-50"
                >
                  {findingTeam ? (
                    <>
                      <Loader2 className="w-4 h-4 animate-spin" />
                      <span>Searching...</span>
                    </>
                  ) : (
                    <>
                      <Search className="w-4 h-4" />
                      <span>Find Team</span>
                    </>
                  )}
                </button>
              </form>
            </div>

            {findError && (
              <div className="p-4 rounded-xl bg-neonrose-950/40 border border-neonrose-500/40 text-xs text-neonrose-200 flex items-center gap-2">
                <AlertCircle className="w-4 h-4 text-neonrose-400 shrink-0" />
                <span>{findError}</span>
              </div>
            )}

            {findingTeam ? (
              <LoadingSpinner text="Retrieving team mapping and shared paper information..." />
            ) : findResult && !findResult.found ? (
              <EmptyState
                title="No Team Assignment Found"
                description={findResult.message || 'No team mapping has been uploaded for this roll number yet.'}
              />
            ) : findResult?.found && findResult?.team ? (
              renderTeamInfoView(findResult.team)
            ) : null}
          </div>
        )}
      </div>

      {/* Team Full Details Modal */}
      <Modal
        isOpen={detailModal.isOpen}
        onClose={() => setDetailModal({ isOpen: false, loading: false, team: null })}
        title={detailModal.team ? `Team ${detailModal.team.teamName} — Complete Information` : 'Team Details'}
        maxWidth="max-w-4xl"
      >
        {detailModal.loading ? (
          <LoadingSpinner text="Loading complete team data..." />
        ) : (
          renderTeamInfoView(detailModal.team)
        )}
      </Modal>

      {/* Edit Team Modal */}
      <Modal
        isOpen={editModal.isOpen}
        onClose={() => !editModal.saving && setEditModal((prev) => ({ ...prev, isOpen: false }))}
        title="Edit Team Mapping"
        subtitle="Update team name, serial number, or member roll numbers without losing existing paper submissions"
        maxWidth="max-w-md"
      >
        <form onSubmit={handleSaveEditTeam} className="space-y-4">
          {editModal.error && (
            <div className="p-3 rounded-xl bg-neonrose-950/50 border border-neonrose-500/40 text-xs text-neonrose-200">
              {editModal.error}
            </div>
          )}
          <div className="grid grid-cols-3 gap-3">
            <div>
              <label className="block text-xs font-semibold text-slate-300 mb-1.5">S.No</label>
              <input
                type="text"
                value={editModal.serialNumber}
                onChange={(e) => setEditModal((prev) => ({ ...prev, serialNumber: e.target.value }))}
                className="w-full px-3 py-2 bg-jet-800 border border-jet-600 rounded-xl text-xs sm:text-sm text-white font-mono"
              />
            </div>
            <div className="col-span-2">
              <label className="block text-xs font-semibold text-slate-300 mb-1.5">Team Name</label>
              <input
                type="text"
                required
                value={editModal.teamName}
                onChange={(e) => setEditModal((prev) => ({ ...prev, teamName: e.target.value }))}
                className="w-full px-3 py-2 bg-jet-800 border border-jet-600 rounded-xl text-xs sm:text-sm text-white"
              />
            </div>
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-300 mb-1.5">
              Member Roll Numbers (comma or newline separated)
            </label>
            <textarea
              rows={3}
              required
              value={editModal.rollNumbersText}
              onChange={(e) => setEditModal((prev) => ({ ...prev, rollNumbersText: e.target.value }))}
              className="w-full px-3 py-2 bg-jet-800 border border-jet-600 rounded-xl text-xs sm:text-sm text-white font-mono uppercase"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2 border-t border-jet-750">
            <button
              type="button"
              disabled={editModal.saving}
              onClick={() => setEditModal((prev) => ({ ...prev, isOpen: false }))}
              className="px-4 py-2 rounded-xl bg-jet-800 text-slate-300 border border-jet-600 text-xs font-semibold"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={editModal.saving}
              className="px-4 py-2 rounded-xl bg-cerulean-600 hover:bg-cerulean-500 text-white text-xs font-semibold flex items-center gap-1.5 disabled:opacity-50"
            >
              {editModal.saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : null}
              <span>{editModal.saving ? 'Saving...' : 'Save Team Mapping'}</span>
            </button>
          </div>
        </form>
      </Modal>

      {/* Delete Team Mapping Confirmation */}
      <ConfirmModal
        isOpen={deleteModal.isOpen}
        onClose={() => setDeleteModal({ isOpen: false, team: null, isLoading: false })}
        onConfirm={handleConfirmDeleteTeam}
        actionType="delete"
        itemName={deleteModal.team ? `Team ${deleteModal.team.teamName}` : ''}
        consequences={[
          `Removes team mapping for "${deleteModal.team?.teamName}" (${(deleteModal.team?.memberRolls || []).join(', ')}).`,
          'Student accounts and uploaded documents are preserved.',
        ]}
        isLoading={deleteModal.isLoading}
      />
    </DashboardLayout>
  );
};
