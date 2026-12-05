import React, { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import {
  FileText,
  CheckCircle2,
  AlertCircle,
  Edit3,
  X,
  Sparkles,
  Copy,
  Check,
  Calendar,
  Layers,
  GraduationCap,
  ArrowRight,
  UploadCloud,
  ExternalLink,
  FileUp,
  Loader2,
  Users,
  Compass,
  MessageSquare,
} from 'lucide-react';
import { DashboardLayout } from '../../components/layout/DashboardLayout';
import { LoadingSpinner } from '../../components/common/LoadingSpinner';
import { Badge } from '../../components/common/Badge';
import { papersApi } from '../../api/papersApi';
import { conferencesApi } from '../../api/conferencesApi';
import { teamsApi } from '../../api/teamsApi';
import { resolveFileUrl } from '../../api/apiClient';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { formatDate } from '../../utils/dateUtils';

export const BasePaperTitle = () => {
  const { user } = useAuth();
  const toast = useToast();

  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [hasPaper, setHasPaper] = useState(false);
  const [paper, setPaper] = useState(null);
  const [team, setTeam] = useState(null);
  const [tracking, setTracking] = useState(null);
  const [conferences, setConferences] = useState([]);
  const [selectedConfId, setSelectedConfId] = useState('');
  const [savingConf, setSavingConf] = useState(false);

  // Form State
  const [titleInput, setTitleInput] = useState('');
  const [pdfFile, setPdfFile] = useState(null);
  const [isEditing, setIsEditing] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');
  const [copied, setCopied] = useState(false);

  const studentDisplayName = user?.name || user?.studentName || user?.rollNumber || 'Student';

  const fetchPaper = async () => {
    setLoading(true);
    setErrorMsg('');
    try {
      const [data, confList] = await Promise.all([
        papersApi.getMyPaper(),
        conferencesApi.getConferences('student').catch(() => []),
      ]);
      setHasPaper(data.hasPaper);
      setPaper(data.paper);
      setTeam(data.team || null);
      setTracking(data.tracking || null);
      setConferences(Array.isArray(confList) ? confList : []);
      setSelectedConfId(data.tracking?.selectedConferenceId || '');
      if (data.hasPaper && data.paper) {
        setTitleInput(data.paper.title);
      } else {
        setTitleInput('');
      }
      setPdfFile(null);
    } catch (err) {
      toast.error(err.message || 'Failed to load paper details');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchPaper();
  }, []);

  const handleFileSelect = (e) => {
    const selected = e.target.files?.[0];
    if (!selected) return;

    const isPdf = selected.name.toLowerCase().endsWith('.pdf') || selected.type === 'application/pdf';
    if (!isPdf) {
      setErrorMsg('Only PDF (.pdf) files are accepted for your Base Paper upload.');
      return;
    }

    if (selected.size > 10 * 1024 * 1024) {
      setErrorMsg('PDF file exceeds maximum allowed size of 10MB.');
      return;
    }

    setErrorMsg('');
    setPdfFile(selected);
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    const cleanTitle = titleInput.trim();

    if (!cleanTitle) {
      setErrorMsg('Please enter a base paper title.');
      return;
    }
    if (cleanTitle.length < 3) {
      setErrorMsg('Paper title must be at least 3 characters.');
      return;
    }
    if (cleanTitle.length > 400) {
      setErrorMsg('Paper title cannot exceed 400 characters.');
      return;
    }

    const hasExistingPdf = Boolean(paper?.pdfUrl);
    if (!pdfFile && !hasExistingPdf) {
      setErrorMsg('Uploading your Base Paper PDF document is mandatory.');
      return;
    }

    setSubmitting(true);
    setErrorMsg('');

    try {
      let pdfUrl = paper?.pdfUrl || '';
      let pdfFileName = paper?.pdfFileName || '';
      let pdfPublicId = paper?.pdfPublicId || '';
      let pdfResourceType = null;

      if (pdfFile) {
        const uploadRes = await papersApi.uploadBasePaperPdf(pdfFile);
        if (!uploadRes || !uploadRes.fileUrl) {
          throw new Error('Failed to upload Base Paper PDF. Please try again.');
        }
        pdfUrl = uploadRes.fileUrl;
        pdfFileName = uploadRes.fileName || pdfFile.name;
        pdfPublicId = uploadRes.publicId || null;
        pdfResourceType = uploadRes.resourceType || null;
      }

      const payload = {
        title: cleanTitle,
        pdfUrl,
        pdfFileName,
        pdfPublicId,
        pdfResourceType,
      };

      const res = hasPaper
        ? await papersApi.updateMyPaper(payload)
        : await papersApi.submitMyPaper(payload);

      toast.success(res.message || 'Base paper title and PDF saved successfully!');
      setHasPaper(true);
      setPaper(res.paper);
      if (res.team) setTeam(res.team);
      if (res.tracking) setTracking(res.tracking);
      setPdfFile(null);
      setIsEditing(false);
      setErrorMsg('');
    } catch (err) {
      const msg = err.message || 'Failed to save base paper title & PDF';
      setErrorMsg(msg);
      toast.error(msg);
    } finally {
      setSubmitting(false);
    }
  };

  const handleSelectConference = async (e) => {
    e.preventDefault();
    if (!team?.teamId) return;
    if (!selectedConfId) {
      toast.error('Please choose a conference from the dropdown first.');
      return;
    }
    setSavingConf(true);
    try {
      const updated = await teamsApi.selectTeamConference(team.teamId, selectedConfId);
      setTracking(updated?.tracking || updated);
      toast.success(`Selected conference updated for Team ${team.teamName}!`);
    } catch (err) {
      toast.error(err.message || 'Failed to update shared conference selection');
    } finally {
      setSavingConf(false);
    }
  };

  const handleCopyPaperId = () => {
    if (!paper?.paperId) return;
    navigator.clipboard.writeText(paper.paperId);
    setCopied(true);
    toast.success('Paper ID copied to clipboard');
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <DashboardLayout>
      <div className="space-y-6">
        {/* Header */}
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 pb-5 border-b border-jet-700/60">
          <div>
            <div className="flex items-center gap-2">
              <span className="p-2 rounded-xl bg-cerulean-950/60 text-cerulean-400 border border-cerulean-500/20">
                <FileText className="w-5 h-5" />
              </span>
              <h1 className="text-2xl font-bold tracking-tight text-white font-display">
                Base Paper Title & Document
              </h1>
            </div>
            <p className="mt-1 text-sm text-slate-400">
              Register and manage your research base paper title and mandatory PDF document for faculty review.
            </p>
          </div>
        </div>

        {loading ? (
          <div className="py-20 flex justify-center">
            <LoadingSpinner text="Checking base paper registration..." />
          </div>
        ) : (
          <div className="max-w-4xl space-y-6">
            {/* Team Context Banner */}
            {team ? (
              <div className="p-4 rounded-2xl bg-cerulean-950/30 border border-cerulean-500/30 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div className="flex items-start gap-3">
                  <div className="p-2 rounded-xl bg-cerulean-900/50 text-cerulean-300 border border-cerulean-500/30 shrink-0">
                    <Users className="w-5 h-5" />
                  </div>
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs font-bold uppercase tracking-wider text-cerulean-300">
                        Shared Team Submission
                      </span>
                      <span className="px-2.5 py-0.5 rounded-full text-xs font-bold bg-cerulean-600/30 text-white border border-cerulean-400/40">
                        Team {team.teamName}
                      </span>
                      {team.serialNumber && (
                        <span className="text-[11px] font-mono text-slate-400">
                          S.No #{team.serialNumber}
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-slate-300 mt-1">
                      Team Members:{' '}
                      <span className="font-mono text-white">
                        {(team.memberRolls || []).join(', ')}
                      </span>{' '}
                      • Any update to the title, PDF, or target conference applies to all teammates.
                    </p>
                  </div>
                </div>
                <Link
                  to="/student/team-management"
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-jet-800 hover:bg-jet-750 text-cerulean-300 border border-cerulean-500/30 text-xs font-semibold shrink-0"
                >
                  <span>Find Your Team</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </Link>
              </div>
            ) : (
              <div className="p-3.5 rounded-xl bg-amber-950/30 border border-amber-500/30 text-xs text-amber-200 flex items-center justify-between gap-3">
                <span>You are not yet assigned to a team mapping. Your paper will automatically sync once mapped.</span>
                <Link
                  to="/student/team-management"
                  className="text-cerulean-300 hover:text-cerulean-200 font-semibold shrink-0"
                >
                  Check Team Management →
                </Link>
              </div>
            )}

            {/* Error Message Alert */}
            {errorMsg && (
              <div className="p-4 rounded-xl bg-neonrose-950/40 border border-neonrose-500/30 text-neonrose-200 flex items-start gap-3 animate-fade-in shadow-lg">
                <AlertCircle className="w-5 h-5 text-neonrose-400 shrink-0 mt-0.5" />
                <div className="text-sm">
                  <p className="font-semibold text-neonrose-300">Submission Not Accepted</p>
                  <p className="mt-0.5 text-neonrose-200/90 leading-relaxed">{errorMsg}</p>
                </div>
              </div>
            )}

            {/* State A: Student has already registered a paper and is not editing */}
            {hasPaper && paper && !isEditing ? (
              <div className="bg-jet-900 border border-jet-700/60 rounded-2xl p-6 sm:p-8 shadow-card-dark relative overflow-hidden">
                <div className="absolute top-0 right-0 w-72 h-72 bg-cerulean-500/5 rounded-full blur-3xl pointer-events-none" />

                <div className="flex flex-col md:flex-row md:items-start justify-between gap-6">
                  <div className="space-y-4 flex-1">
                    <div className="flex flex-wrap items-center gap-2.5">
                      <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-emerald-950/80 text-emerald-300 border border-emerald-500/30">
                        <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
                        Registered & Approved
                      </span>

                      <div className="flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-mono font-medium bg-jet-800 text-cerulean-300 border border-cerulean-500/30">
                        <span>Paper ID: {paper.paperId}</span>
                        <button
                          onClick={handleCopyPaperId}
                          className="hover:text-white transition-colors"
                          title="Copy Paper ID"
                        >
                          {copied ? (
                            <Check className="w-3.5 h-3.5 text-emerald-400" />
                          ) : (
                            <Copy className="w-3.5 h-3.5" />
                          )}
                        </button>
                      </div>
                    </div>

                    <div>
                      <h2 className="text-xl sm:text-2xl font-bold text-white tracking-tight leading-snug">
                        {paper.title}
                      </h2>
                    </div>

                    {/* Base Paper PDF Preview / Link Box */}
                    <div className="p-3.5 rounded-xl bg-jet-850 border border-jet-700/70 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                      <div className="flex items-center gap-3 min-w-0">
                        <div className="p-2 rounded-lg bg-purple-950/60 text-purple-300 border border-purple-500/30 shrink-0">
                          <FileText className="w-4 h-4" />
                        </div>
                        <div className="min-w-0">
                          <span className="text-[11px] uppercase font-bold text-slate-400 block">
                            Uploaded Base Paper PDF
                          </span>
                          <p className="text-xs sm:text-sm font-medium text-white truncate">
                            {paper.pdfFileName || 'base_paper.pdf'}
                          </p>
                        </div>
                      </div>

                      {paper.pdfUrl ? (
                        <a
                          href={resolveFileUrl(paper.pdfUrl)}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-xl bg-cerulean-600/20 hover:bg-cerulean-600/30 text-cerulean-300 border border-cerulean-500/40 text-xs font-semibold transition-all shrink-0"
                        >
                          <span>View PDF</span>
                          <ExternalLink className="w-3.5 h-3.5" />
                        </a>
                      ) : (
                        <span className="text-xs text-amber-400 font-medium">
                          PDF not uploaded yet — click Edit to upload
                        </span>
                      )}
                    </div>

                    {/* Metadata chips */}
                    <div className="pt-2 grid grid-cols-1 sm:grid-cols-3 gap-3">
                      <div className="p-3 rounded-xl bg-jet-850 border border-jet-700/50">
                        <span className="text-[11px] uppercase font-bold text-slate-400 flex items-center gap-1.5">
                          <GraduationCap className="w-3.5 h-3.5 text-cerulean-400" />{' '}
                          {team ? `Team ${team.teamName}` : 'Student'}
                        </span>
                        <p className="mt-1 text-sm font-semibold text-white truncate">
                          {team
                            ? (team.memberRolls || []).join(', ')
                            : paper.studentName || studentDisplayName}
                        </p>
                        <p className="text-xs text-slate-400 font-mono">
                          Uploaded by {paper.uploadedByRoll || paper.rollNumber || user?.rollNumber}
                        </p>
                      </div>

                      <div className="p-3 rounded-xl bg-jet-850 border border-jet-700/50">
                        <span className="text-[11px] uppercase font-bold text-slate-400 flex items-center gap-1.5">
                          <Layers className="w-3.5 h-3.5 text-cerulean-400" /> Section & Year
                        </span>
                        <p className="mt-1 text-sm font-semibold text-white">
                          Section: {paper.section || user?.section || 'N/A'}
                        </p>
                        <p className="text-xs text-slate-400">
                          {paper.academicYear || user?.academicYear || 'N/A'}
                        </p>
                      </div>

                      <div className="p-3 rounded-xl bg-jet-850 border border-jet-700/50">
                        <span className="text-[11px] uppercase font-bold text-slate-400 flex items-center gap-1.5">
                          <Calendar className="w-3.5 h-3.5 text-cerulean-400" /> Registered On
                        </span>
                        <p className="mt-1 text-sm font-semibold text-white">
                          {formatDate(paper.createdAt || paper.updatedAt)}
                        </p>
                        <p className="text-xs text-slate-400">Unique Lock Active</p>
                      </div>
                    </div>
                  </div>

                  {/* Actions */}
                  <div className="flex md:flex-col items-center gap-3 shrink-0">
                    <button
                      onClick={() => {
                        setTitleInput(paper.title || '');
                        setPdfFile(null);
                        setErrorMsg('');
                        setIsEditing(true);
                      }}
                      className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl text-xs sm:text-sm font-semibold text-white bg-jet-800 hover:bg-jet-750 border border-jet-600 transition-all shadow-sm"
                    >
                      <Edit3 className="w-4 h-4 text-cerulean-400" />
                      <span>Edit Title & PDF</span>
                    </button>
                  </div>
                </div>
              </div>
            ) : null}

            {/* State B: Adding a new paper OR Editing the existing paper */}
            {(!hasPaper || isEditing) && (
              <div className="bg-jet-900 border border-jet-700/60 rounded-2xl p-6 sm:p-8 shadow-card-dark">
                <div className="mb-6">
                  <div className="flex items-center justify-between">
                    <h2 className="text-lg font-bold text-white flex items-center gap-2">
                      <Sparkles className="w-5 h-5 text-cerulean-400" />
                      {isEditing ? 'Edit Base Paper Title & PDF' : 'Add Your Base Paper Title & PDF'}
                    </h2>
                    {isEditing && (
                      <button
                        type="button"
                        disabled={submitting}
                        onClick={() => {
                          setIsEditing(false);
                          setTitleInput(paper?.title || '');
                          setPdfFile(null);
                          setErrorMsg('');
                        }}
                        className="text-xs text-slate-400 hover:text-white flex items-center gap-1 transition-colors disabled:opacity-50"
                      >
                        <X className="w-4 h-4" /> Cancel
                      </button>
                    )}
                  </div>
                  <p className="mt-1.5 text-xs sm:text-sm text-slate-400 leading-relaxed">
                    Enter your exact base research paper title and upload the base paper PDF document. Both fields are mandatory and visible to your Coordinator and Admin.
                  </p>
                </div>

                <form onSubmit={handleSubmit} className="space-y-5">
                  <div>
                    <label className="block text-xs font-semibold text-slate-300 uppercase tracking-wider mb-2">
                      Base Paper Title <span className="text-neonrose-400">*</span>
                    </label>
                    <textarea
                      rows={3}
                      value={titleInput}
                      onChange={(e) => {
                        setTitleInput(e.target.value);
                        if (errorMsg) setErrorMsg('');
                      }}
                      placeholder="e.g. Breast Cancer Detection Using Federated Learning in Healthcare Systems"
                      className="w-full px-4 py-3 rounded-xl bg-jet-950 border border-jet-700 text-white placeholder-slate-500 text-sm focus:outline-none focus:border-cerulean-500 focus:ring-1 focus:ring-cerulean-500 transition-all resize-none"
                      maxLength={400}
                      required
                      disabled={submitting}
                    />
                    <div className="flex items-center justify-between mt-2 text-xs text-slate-500">
                      <span>Inner and edge whitespaces are automatically normalized.</span>
                      <span className={titleInput.length > 380 ? 'text-amber-400' : ''}>
                        {titleInput.length} / 400
                      </span>
                    </div>
                  </div>

                  {/* Mandatory Base Paper PDF Upload */}
                  <div>
                    <label className="block text-xs font-semibold text-slate-300 uppercase tracking-wider mb-2">
                      Base Paper Document (PDF Only) <span className="text-neonrose-400">*</span>
                    </label>

                    {isEditing && paper?.pdfUrl && !pdfFile && (
                      <div className="mb-3 p-3 rounded-xl bg-emerald-950/30 border border-emerald-500/30 flex items-center justify-between text-xs">
                        <div className="flex items-center gap-2 text-emerald-200 truncate">
                          <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
                          <span className="truncate">
                            Current PDF: <strong className="text-white">{paper.pdfFileName || 'base_paper.pdf'}</strong>
                          </span>
                        </div>
                        <a
                          href={resolveFileUrl(paper.pdfUrl)}
                          target="_blank"
                          rel="noreferrer"
                          className="text-cerulean-400 hover:text-cerulean-300 underline font-semibold shrink-0 ml-2 inline-flex items-center gap-1"
                        >
                          View <ExternalLink className="w-3 h-3" />
                        </a>
                      </div>
                    )}

                    <label className="flex flex-col items-center justify-center p-6 border-2 border-dashed border-jet-600 hover:border-cerulean-500 rounded-2xl bg-jet-950/60 cursor-pointer transition-all group">
                      <UploadCloud className="w-8 h-8 text-cerulean-400 group-hover:text-cerulean-300 mb-2 transition-colors" />
                      {pdfFile ? (
                        <div className="text-center">
                          <span className="text-xs sm:text-sm font-semibold text-emerald-300 flex items-center justify-center gap-1.5">
                            <FileUp className="w-4 h-4" />
                            {pdfFile.name}
                          </span>
                          <span className="text-[11px] text-slate-400 block mt-0.5">
                            {(pdfFile.size / (1024 * 1024)).toFixed(2)} MB • Click to choose a different PDF
                          </span>
                        </div>
                      ) : (
                        <div className="text-center">
                          <span className="text-xs sm:text-sm font-semibold text-white">
                            {isEditing && paper?.pdfUrl
                              ? 'Upload a new PDF to replace current paper (Optional)'
                              : 'Click to select Base Paper PDF (Required)'}
                          </span>
                          <span className="text-[11px] text-slate-400 block mt-1">
                            PDF (.pdf) format only • Max 10MB • Stored securely in Cloudinary
                          </span>
                        </div>
                      )}
                      <input
                        type="file"
                        accept=".pdf,application/pdf"
                        onChange={handleFileSelect}
                        disabled={submitting}
                        className="hidden"
                      />
                    </label>
                  </div>

                  {/* Student details confirmation */}
                  <div className="p-3.5 rounded-xl bg-jet-950/70 border border-jet-800 text-xs text-slate-400 flex flex-wrap items-center justify-between gap-3">
                    <div className="flex items-center gap-2">
                      <span className="text-slate-400">Submitting as:</span>
                      <span className="font-semibold text-white">{studentDisplayName}</span>
                      <span className="font-mono text-cerulean-400">({user?.rollNumber})</span>
                    </div>
                    <div className="flex items-center gap-3">
                      <span>Section: <strong className="text-white">{user?.section || 'N/A'}</strong></span>
                      <span>Year: <strong className="text-white">{user?.academicYear || 'N/A'}</strong></span>
                    </div>
                  </div>

                  <div className="flex items-center justify-end gap-3 pt-3 border-t border-jet-700/60">
                    {isEditing && (
                      <button
                        type="button"
                        onClick={() => {
                          setIsEditing(false);
                          setTitleInput(paper?.title || '');
                          setPdfFile(null);
                          setErrorMsg('');
                        }}
                        disabled={submitting}
                        className="px-4 py-2.5 rounded-xl text-xs sm:text-sm font-semibold text-slate-300 hover:text-white bg-jet-800 hover:bg-jet-750 transition-colors disabled:opacity-50"
                      >
                        Cancel
                      </button>
                    )}
                    <button
                      type="submit"
                      disabled={submitting || !titleInput.trim() || (!pdfFile && !paper?.pdfUrl)}
                      className="inline-flex items-center justify-center gap-2 px-6 py-2.5 rounded-xl text-xs sm:text-sm font-semibold text-white bg-cerulean-600 hover:bg-cerulean-500 disabled:opacity-50 disabled:cursor-not-allowed transition-all shadow-glow-cerulean"
                    >
                      {submitting ? (
                        <>
                          <Loader2 className="w-4 h-4 animate-spin" />
                          <span>Uploading PDF & Saving...</span>
                        </>
                      ) : (
                        <>
                          <span>{isEditing ? 'Save Changes' : 'Add Base Paper Title & PDF'}</span>
                          <ArrowRight className="w-4 h-4" />
                        </>
                      )}
                    </button>
                  </div>
                </form>
              </div>
            )}

            {/* Shared Team Target Conference & Tracking Card */}
            {team && (
              <div className="bg-jet-900 border border-jet-700/60 rounded-2xl p-6 shadow-card-dark space-y-4">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-jet-800 pb-4">
                  <div className="flex items-center gap-2.5">
                    <Compass className="w-5 h-5 text-cerulean-400" />
                    <div>
                      <h3 className="text-base font-bold text-white">
                        Shared Target Conference & Tracking ({team.teamName})
                      </h3>
                      <p className="text-xs text-slate-400">
                        Either team member can select the shared target conference and view faculty tracking updates.
                      </p>
                    </div>
                  </div>
                  {tracking?.submissionStatus && <Badge status={tracking.submissionStatus} />}
                </div>

                <form onSubmit={handleSelectConference} className="flex flex-col sm:flex-row gap-3 items-stretch sm:items-end">
                  <div className="flex-1">
                    <label className="block text-xs font-semibold text-slate-300 mb-1.5">
                      Selected Target Conference (Team-Wide)
                    </label>
                    <select
                      value={selectedConfId}
                      onChange={(e) => setSelectedConfId(e.target.value)}
                      disabled={savingConf}
                      className="w-full px-3.5 py-2.5 rounded-xl bg-jet-950 border border-jet-700 text-sm text-white focus:outline-none focus:border-cerulean-500"
                    >
                      <option value="">-- Select Target Conference --</option>
                      {conferences.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.shortName} — {c.fullName}
                        </option>
                      ))}
                    </select>
                  </div>
                  <button
                    type="submit"
                    disabled={savingConf || !selectedConfId}
                    className="px-5 py-2.5 rounded-xl bg-cerulean-600 hover:bg-cerulean-500 text-white text-xs font-semibold transition-all disabled:opacity-50 shrink-0"
                  >
                    {savingConf ? 'Saving...' : 'Save Shared Conference'}
                  </button>
                </form>

                {tracking && (
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-2">
                    <div className="p-3 rounded-xl bg-jet-950/60 border border-jet-800">
                      <span className="text-[10px] uppercase text-slate-400 font-bold block">Submission</span>
                      <div className="mt-1"><Badge status={tracking.submissionStatus || 'Not Started'} /></div>
                    </div>
                    <div className="p-3 rounded-xl bg-jet-950/60 border border-jet-800">
                      <span className="text-[10px] uppercase text-slate-400 font-bold block">Review</span>
                      <div className="mt-1"><Badge status={tracking.reviewStatus || 'Pending'} /></div>
                    </div>
                    <div className="p-3 rounded-xl bg-jet-950/60 border border-jet-800">
                      <span className="text-[10px] uppercase text-slate-400 font-bold block">Approval</span>
                      <div className="mt-1"><Badge status={tracking.approvalStatus || 'Pending'} /></div>
                    </div>
                    <div className="p-3 rounded-xl bg-jet-950/60 border border-jet-800">
                      <span className="text-[10px] uppercase text-slate-400 font-bold block">Publication</span>
                      <div className="mt-1"><Badge status={tracking.publicationStatus || 'Pending'} /></div>
                    </div>
                  </div>
                )}

                {(tracking?.coordinatorRemarks || tracking?.adminRemarks) && (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
                    {tracking?.coordinatorRemarks && (
                      <div className="p-3 rounded-xl bg-jet-950/60 border border-jet-800 text-xs">
                        <span className="text-[10px] uppercase font-bold text-cerulean-300 flex items-center gap-1 mb-1">
                          <MessageSquare className="w-3 h-3" /> Coordinator Remarks
                        </span>
                        <p className="text-slate-200">{tracking.coordinatorRemarks}</p>
                      </div>
                    )}
                    {tracking?.adminRemarks && (
                      <div className="p-3 rounded-xl bg-jet-950/60 border border-jet-800 text-xs">
                        <span className="text-[10px] uppercase font-bold text-purple-300 flex items-center gap-1 mb-1">
                          <MessageSquare className="w-3 h-3" /> Admin Remarks
                        </span>
                        <p className="text-slate-200">{tracking.adminRemarks}</p>
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </DashboardLayout>
  );
};
