import React, { useState, useEffect } from 'react';
import {
  User,
  Mail,
  Phone,
  GraduationCap,
  Layers,
  Link2,
  FileText,
  Save,
  ExternalLink,
  Loader2,
  AlertCircle,
  CheckCircle2,
} from 'lucide-react';
import { DashboardLayout } from '../../components/layout/DashboardLayout';
import { Badge } from '../../components/common/Badge';
import { ChangePasswordWithOtp } from '../../components/common/ChangePasswordWithOtp';
import { studentsApi } from '../../api/studentsApi';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';

const URL_REGEX = /^https?:\/\/[^\s/$.?#].[^\s]*$/i;

export const StudentProfile = () => {
  const { user, updateUser } = useAuth();
  const toast = useToast();

  const [detailsLoading, setDetailsLoading] = useState(true);
  const [savingDetails, setSavingDetails] = useState(false);
  const [detailsError, setDetailsError] = useState('');
  const [detailsSavedAt, setDetailsSavedAt] = useState(null);
  const [formDetails, setFormDetails] = useState({
    payslipLink: user?.payslipLink || '',
    paperLink: user?.paperLink || '',
    proposedTitle: user?.proposedTitle || '',
    studentMentor: user?.studentMentor || '',
  });

  useEffect(() => {
    let mounted = true;
    const fetchDetails = async () => {
      setDetailsLoading(true);
      try {
        const data = await studentsApi.getMyDetails();
        if (mounted && data) {
          setFormDetails({
            payslipLink: data.payslipLink || '',
            paperLink: data.paperLink || '',
            proposedTitle: data.proposedTitle || '',
            studentMentor: data.studentMentor || '',
          });
          setDetailsSavedAt(data.detailsUpdatedAt || null);
        }
      } catch {
        // Fallback smoothly to current auth user fields
      } finally {
        if (mounted) setDetailsLoading(false);
      }
    };
    fetchDetails();
    return () => {
      mounted = false;
    };
  }, []);

  const handleSaveDetails = async (e) => {
    e.preventDefault();
    const cleanUrl = formDetails.payslipLink.trim();
    const cleanPaperUrl = formDetails.paperLink.trim();
    const cleanTitle = formDetails.proposedTitle.trim();
    const cleanMentor = formDetails.studentMentor.trim();

    if (cleanPaperUrl && !URL_REGEX.test(cleanPaperUrl)) {
      setDetailsError('Please enter a valid Base Paper URL starting with http:// or https://');
      return;
    }
    if (cleanUrl && !URL_REGEX.test(cleanUrl)) {
      setDetailsError('Please enter a valid Payslip URL starting with http:// or https://');
      return;
    }

    setDetailsError('');
    setSavingDetails(true);
    try {
      const res = await studentsApi.updateMyDetails({
        payslipLink: cleanUrl,
        paperLink: cleanPaperUrl,
        proposedTitle: cleanTitle,
        studentMentor: cleanMentor,
      });
      setFormDetails({
        payslipLink: res.payslipLink || '',
        paperLink: res.paperLink || '',
        proposedTitle: res.proposedTitle || '',
        studentMentor: res.studentMentor || '',
      });
      setDetailsSavedAt(res.detailsUpdatedAt || new Date().toISOString());
      updateUser({
        payslipLink: res.payslipLink || '',
        paperLink: res.paperLink || '',
        proposedTitle: res.proposedTitle || '',
        studentMentor: res.studentMentor || '',
      });
      toast.success(res.message || 'Additional details saved successfully!');
    } catch (err) {
      const msg = err.message || 'Failed to save your details.';
      setDetailsError(msg);
      toast.error(msg);
    } finally {
      setSavingDetails(false);
    }
  };

  return (
    <DashboardLayout
      title="Student Profile & Account Settings"
      subtitle="View your enrolled academic cohort details, manage project details, and update credentials"
    >
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 items-start">
        {/* Left Col: Student Bio Card */}
        <div className="p-6 rounded-2xl bg-jet-900 border border-jet-700/60 shadow-card-dark space-y-5">
          <div className="flex items-center gap-4">
            <div className="w-16 h-16 rounded-2xl bg-gradient-to-tr from-cyan-600 to-cerulean-500 flex items-center justify-center text-white text-2xl font-bold shadow-glow-cerulean/20">
              {(user?.name || user?.studentName || user?.rollNumber || 'S').charAt(0).toUpperCase()}
            </div>
            <div>
              <h3 className="text-lg font-bold text-white">
                {user?.name || user?.studentName || user?.rollNumber || 'Student'}
              </h3>
              <p className="text-xs font-mono text-cerulean-400 font-bold mt-0.5">
                Roll No: {user?.rollNumber}
              </p>
              <div className="flex flex-wrap items-center gap-1.5 mt-1">
                <Badge status={user?.role || 'student'} />
                {user?.teamName && (
                  <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-cerulean-950/70 text-cerulean-300 border border-cerulean-500/30">
                    Team {user.teamName}
                  </span>
                )}
              </div>
            </div>
          </div>

          <div className="divide-y divide-jet-750 text-xs">
            <div className="py-2.5 flex items-center justify-between">
              <span className="text-slate-400">Full Name:</span>
              <span className="font-bold text-white">{user?.name || user?.studentName || 'N/A'}</span>
            </div>
            <div className="py-2.5 flex items-center justify-between">
              <span className="text-slate-400">Class Section:</span>
              <span className="font-bold text-white">{user?.section}</span>
            </div>
            <div className="py-2.5 flex items-center justify-between">
              <span className="text-slate-400">Academic Year:</span>
              <span className="font-mono text-white">{user?.academicYear}</span>
            </div>
            <div className="py-2.5 flex items-center justify-between">
              <span className="text-slate-400">Email ID:</span>
              <span className="text-slate-200">{user?.email}</span>
            </div>
            <div className="py-2.5 flex items-center justify-between">
              <span className="text-slate-400">Phone:</span>
              <span className="text-slate-200">{user?.phoneNumber || 'N/A'}</span>
            </div>
          </div>
        </div>

        {/* Right 2 Cols: Additional Details Form + Change Password With OTP */}
        <div className="lg:col-span-2 space-y-6">
          <div className="p-6 rounded-2xl bg-jet-900 border border-jet-700/60 shadow-card-dark space-y-5">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-3 border-b border-jet-800">
              <div>
                <h3 className="text-base font-bold text-white flex items-center gap-2">
                  <FileText className="w-5 h-5 text-cerulean-400" />
                  Additional Student &amp; Project Details
                </h3>
                <p className="text-xs text-slate-400 mt-0.5">
                  Save your Base Paper Link, Payslip Link, Proposed Title, and Student Mentor details. Changes are saved to your profile and reflected in coordinator exports.
                </p>
              </div>
              {detailsSavedAt && (
                <span className="inline-flex items-center gap-1 text-[11px] text-emerald-400 font-medium shrink-0">
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  Saved
                </span>
              )}
            </div>

            {detailsError && (
              <div className="p-3 rounded-xl bg-neonrose-950/50 border border-neonrose-500/40 text-xs text-neonrose-200 flex items-center gap-2">
                <AlertCircle className="w-4 h-4 text-neonrose-400 shrink-0" />
                <span>{detailsError}</span>
              </div>
            )}

            {detailsLoading ? (
              <div className="py-8 flex items-center justify-center gap-2 text-xs text-slate-400">
                <Loader2 className="w-4 h-4 animate-spin text-cerulean-400" />
                Loading saved student details...
              </div>
            ) : (
              <form onSubmit={handleSaveDetails} className="space-y-4">
                <div>
                  <label className="block text-xs font-semibold text-slate-300 mb-1.5 flex items-center gap-1.5">
                    <Link2 className="w-3.5 h-3.5 text-cerulean-400" />
                    Base Paper Link
                  </label>
                  <div className="flex gap-2">
                    <input
                      type="url"
                      value={formDetails.paperLink}
                      onChange={(e) => {
                        setFormDetails((prev) => ({ ...prev, paperLink: e.target.value }));
                        if (detailsError) setDetailsError('');
                      }}
                      placeholder="https://ieeexplore.ieee.org/... or base paper URL"
                      disabled={savingDetails}
                      className="flex-1 px-3.5 py-2.5 bg-jet-950 border border-jet-700 rounded-xl text-xs sm:text-sm text-white placeholder-slate-500 focus:outline-none focus:border-cerulean-500 transition-colors"
                    />
                    {formDetails.paperLink.trim() && URL_REGEX.test(formDetails.paperLink.trim()) && (
                      <a
                        href={formDetails.paperLink.trim()}
                        target="_blank"
                        rel="noreferrer"
                        className="px-3 py-2 rounded-xl bg-jet-800 hover:bg-jet-750 text-cerulean-300 border border-jet-600 text-xs font-semibold inline-flex items-center gap-1 shrink-0"
                        title="Open Base Paper Link"
                      >
                        <ExternalLink className="w-3.5 h-3.5" />
                        Open
                      </a>
                    )}
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-300 mb-1.5 flex items-center gap-1.5">
                    <Link2 className="w-3.5 h-3.5 text-cerulean-400" />
                    Payslip Link
                  </label>
                  <div className="flex gap-2">
                    <input
                      type="url"
                      value={formDetails.payslipLink}
                      onChange={(e) => {
                        setFormDetails((prev) => ({ ...prev, payslipLink: e.target.value }));
                        if (detailsError) setDetailsError('');
                      }}
                      placeholder="https://drive.google.com/... or payment receipt URL"
                      disabled={savingDetails}
                      className="flex-1 px-3.5 py-2.5 bg-jet-950 border border-jet-700 rounded-xl text-xs sm:text-sm text-white placeholder-slate-500 focus:outline-none focus:border-cerulean-500 transition-colors"
                    />
                    {formDetails.payslipLink.trim() && URL_REGEX.test(formDetails.payslipLink.trim()) && (
                      <a
                        href={formDetails.payslipLink.trim()}
                        target="_blank"
                        rel="noreferrer"
                        className="px-3 py-2 rounded-xl bg-jet-800 hover:bg-jet-750 text-cerulean-300 border border-jet-600 text-xs font-semibold inline-flex items-center gap-1 shrink-0"
                        title="Open Payslip Link"
                      >
                        <ExternalLink className="w-3.5 h-3.5" />
                        Open
                      </a>
                    )}
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-300 mb-1.5 flex items-center gap-1.5">
                    <GraduationCap className="w-3.5 h-3.5 text-cerulean-400" />
                    Proposed Title
                  </label>
                  <textarea
                    rows={2}
                    maxLength={400}
                    value={formDetails.proposedTitle}
                    onChange={(e) => setFormDetails((prev) => ({ ...prev, proposedTitle: e.target.value }))}
                    placeholder="Enter your proposed project or research title..."
                    disabled={savingDetails}
                    className="w-full px-3.5 py-2.5 bg-jet-950 border border-jet-700 rounded-xl text-xs sm:text-sm text-white placeholder-slate-500 focus:outline-none focus:border-cerulean-500 transition-colors resize-none"
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-300 mb-1.5 flex items-center gap-1.5">
                    <User className="w-3.5 h-3.5 text-cerulean-400" />
                    Student Mentor
                  </label>
                  <input
                    type="text"
                    maxLength={150}
                    value={formDetails.studentMentor}
                    onChange={(e) => setFormDetails((prev) => ({ ...prev, studentMentor: e.target.value }))}
                    placeholder="e.g. Dr. A. Rajesh Kumar"
                    disabled={savingDetails}
                    className="w-full px-3.5 py-2.5 bg-jet-950 border border-jet-700 rounded-xl text-xs sm:text-sm text-white placeholder-slate-500 focus:outline-none focus:border-cerulean-500 transition-colors"
                  />
                </div>

                <div className="flex items-center justify-end pt-2 border-t border-jet-800">
                  <button
                    type="submit"
                    disabled={savingDetails}
                    className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-cerulean-600 hover:bg-cerulean-500 text-white text-xs sm:text-sm font-semibold shadow-glow-cerulean/30 transition-all disabled:opacity-50"
                  >
                    {savingDetails ? (
                      <>
                        <Loader2 className="w-4 h-4 animate-spin" />
                        <span>Saving Details...</span>
                      </>
                    ) : (
                      <>
                        <Save className="w-4 h-4" />
                        <span>Save Additional Details</span>
                      </>
                    )}
                  </button>
                </div>
              </form>
            )}
          </div>

          <div className="p-6 rounded-2xl bg-jet-900 border border-jet-700/60 shadow-card-dark">
            <ChangePasswordWithOtp />
          </div>
        </div>
      </div>
    </DashboardLayout>
  );
};
