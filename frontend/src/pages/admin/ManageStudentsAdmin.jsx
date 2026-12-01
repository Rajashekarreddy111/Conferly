import React, { useState, useEffect } from 'react';
import {
  GraduationCap,
  Plus,
  FileSpreadsheet,
  Edit2,
  KeyRound,
  Power,
  Search,
  Filter,
  CheckCircle2,
  Trash2,
  Eye,
  EyeOff,
  Loader2,
} from 'lucide-react';
import { DashboardLayout } from '../../components/layout/DashboardLayout';
import { DataTable } from '../../components/common/DataTable';
import { Badge } from '../../components/common/Badge';
import { Modal } from '../../components/common/Modal';
import { ConfirmModal } from '../../components/common/ConfirmModal';
import { ExcelUploadModal } from '../../components/common/ExcelUploadModal';
import { studentsApi } from '../../api/studentsApi';
import { sectionsApi } from '../../api/sectionsApi';
import { useToast } from '../../context/ToastContext';

export const ManageStudentsAdmin = ({ isCoordinatorScope = false, coordinatorSections = [] }) => {
  const [students, setStudents] = useState([]);
  const [sections, setSections] = useState([]);
  const [academicYears, setAcademicYears] = useState([]);
  const [loading, setLoading] = useState(true);

  // Filters
  const [filterYear, setFilterYear] = useState('ALL');
  const [filterSection, setFilterSection] = useState('ALL');
  const [filterStatus, setFilterStatus] = useState('ALL');

  // Modals
  const [modalOpen, setModalOpen] = useState(false);
  const [editingStudent, setEditingStudent] = useState(null);
  const [showPassword, setShowPassword] = useState(false);
  const [formData, setFormData] = useState({
    rollNumber: '',
    name: '',
    email: '',
    phoneNumber: '',
    academicYear: '2025-2026',
    section: '',
    initialPassword: '',
  });

  // Delete Confirmation Modal (Requirement 13)
  const [deleteModal, setDeleteModal] = useState({
    isOpen: false,
    student: null,
    isLoading: false,
  });

  const [selectedStudentIds, setSelectedStudentIds] = useState([]);
  const [bulkDeleteModal, setBulkDeleteModal] = useState({
    isOpen: false,
    isLoading: false,
  });

  const [resetModal, setResetModal] = useState({
    isOpen: false,
    student: null,
    newPassword: '',
    confirmPassword: '',
    showNewPassword: false,
    showConfirmPassword: false,
    isLoading: false,
    error: '',
  });

  const [excelModalOpen, setExcelModalOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [actionLoadingId, setActionLoadingId] = useState(null);
  const toast = useToast();

  const loadData = async () => {
    setLoading(true);
    try {
      const [stuList, secList, ayList] = await Promise.all([
        studentsApi.getStudents(
          isCoordinatorScope ? 'coordinator' : 'admin',
          coordinatorSections
        ),
        sectionsApi.getSections(),
        sectionsApi.getAcademicYears(),
      ]);
      setStudents(stuList || []);
      setSelectedStudentIds((prev) => {
        const validIds = new Set((stuList || []).map((s) => s.id));
        return prev.filter((id) => validIds.has(id));
      });
      setSections(secList || []);
      setAcademicYears(ayList || []);
      if (secList && secList.length > 0 && !formData.section) {
        setFormData((prev) => ({ ...prev, section: secList[0].sectionName }));
      }
    } catch {
      toast.error('Failed to load student roster.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, [isCoordinatorScope]);

  useEffect(() => {
    setSelectedStudentIds([]);
  }, [filterYear, filterSection, filterStatus]);

  const handleOpenAdd = () => {
    setEditingStudent(null);
    setFormData({
      rollNumber: '',
      name: '',
      email: '',
      phoneNumber: '',
      academicYear: '2025-2026',
      section: sections.length > 0 ? sections[0].sectionName : '',
      initialPassword: 'StudentPass@' + Math.floor(1000 + Math.random() * 9000),
    });
    setModalOpen(true);
  };

  const handleOpenEdit = (stu) => {
    setEditingStudent(stu);
    setFormData({
      rollNumber: stu.rollNumber,
      name: stu.name,
      email: stu.email,
      phoneNumber: stu.phoneNumber || '',
      academicYear: stu.academicYear,
      section: stu.section,
      initialPassword: '',
    });
    setModalOpen(true);
  };

  const handleSaveStudent = async (e) => {
    e.preventDefault();
    if (!formData.rollNumber.trim() || !formData.name.trim() || !formData.email.trim()) {
      toast.error('Roll Number, Name, and Email are required.');
      return;
    }

    setSaving(true);
    try {
      if (editingStudent) {
        await studentsApi.updateStudent(editingStudent.id, formData);
        toast.success(`Student ${formData.rollNumber} updated.`);
      } else {
        await studentsApi.addStudent(formData);
        toast.success(`Student ${formData.rollNumber} registered.`);
      }
      setModalOpen(false);
      loadData();
    } catch (err) {
      toast.error(err.message || 'Operation failed.');
    } finally {
      setSaving(false);
    }
  };

  const handleToggleStatus = async (stu) => {
    setActionLoadingId(`status-${stu.id}`);
    try {
      const res = await studentsApi.toggleStudentStatus(stu.id, stu.status);
      toast.success(`Student account ${stu.rollNumber} is now ${res.status}.`);
      loadData();
    } catch (err) {
      toast.error(err.message || 'Failed to toggle account status.');
    } finally {
      setActionLoadingId(null);
    }
  };

  const handleResetPassword = (stu) => {
    setResetModal({
      isOpen: true,
      student: stu,
      newPassword: '',
      confirmPassword: '',
      showNewPassword: false,
      showConfirmPassword: false,
      isLoading: false,
      error: '',
    });
  };

  const handleConfirmResetPassword = async (e) => {
    e.preventDefault();
    if (!resetModal.student) return;

    if (!resetModal.newPassword || resetModal.newPassword.length < 6) {
      setResetModal((prev) => ({
        ...prev,
        error: 'Password must be at least 6 characters long.',
      }));
      return;
    }

    if (resetModal.newPassword !== resetModal.confirmPassword) {
      setResetModal((prev) => ({
        ...prev,
        error: 'Set Password and Confirm Password do not match.',
      }));
      return;
    }

    setResetModal((prev) => ({ ...prev, isLoading: true, error: '' }));
    try {
      const res = await studentsApi.resetStudentPassword(resetModal.student.id, {
        newPassword: resetModal.newPassword,
        confirmPassword: resetModal.confirmPassword,
      });
      toast.success(
        res.message || `Password updated for student ${resetModal.student.rollNumber}.`
      );
      setResetModal({
        isOpen: false,
        student: null,
        newPassword: '',
        confirmPassword: '',
        showNewPassword: false,
        showConfirmPassword: false,
        isLoading: false,
        error: '',
      });
    } catch (err) {
      const errMsg = err.message || 'Failed to reset password.';
      setResetModal((prev) => ({ ...prev, isLoading: false, error: errMsg }));
      toast.error(errMsg);
    }
  };

  const handleDeleteClick = (stu) => {
    setDeleteModal({
      isOpen: true,
      student: stu,
      isLoading: false,
    });
  };

  const handleConfirmDelete = async () => {
    if (!deleteModal.student) return;
    setDeleteModal((prev) => ({ ...prev, isLoading: true }));
    try {
      await studentsApi.deleteStudent(deleteModal.student.id);
      toast.success(`Student ${deleteModal.student.rollNumber} permanently deleted.`);
      setDeleteModal({ isOpen: false, student: null, isLoading: false });
      loadData();
    } catch (err) {
      toast.error(err.message || 'Failed to delete student.');
      setDeleteModal((prev) => ({ ...prev, isLoading: false }));
    }
  };

  // Filter students based on year, section, and status dropdowns
  const filteredStudents = students.filter((stu) => {
    if (filterYear !== 'ALL' && stu.academicYear !== filterYear) return false;
    if (filterSection !== 'ALL' && stu.section !== filterSection) return false;
    if (filterStatus !== 'ALL' && stu.status !== filterStatus) return false;
    return true;
  });

  const handleSelectAllFiltered = () => {
    setSelectedStudentIds(filteredStudents.map((s) => s.id));
  };

  const handleClearSelection = () => {
    setSelectedStudentIds([]);
  };

  const handleBulkDeleteClick = () => {
    if (selectedStudentIds.length === 0) {
      toast.error('Please select at least one student to delete.');
      return;
    }
    setBulkDeleteModal({ isOpen: true, isLoading: false });
  };

  const handleConfirmBulkDelete = async () => {
    if (selectedStudentIds.length === 0) return;
    setBulkDeleteModal((prev) => ({ ...prev, isLoading: true }));
    try {
      const res = await studentsApi.bulkDeleteStudents(selectedStudentIds);
      toast.success(res.message || `Deleted ${selectedStudentIds.length} students.`);
      setSelectedStudentIds([]);
      setBulkDeleteModal({ isOpen: false, isLoading: false });
      loadData();
    } catch (err) {
      toast.error(err.message || 'Failed to delete selected students.');
      setBulkDeleteModal((prev) => ({ ...prev, isLoading: false }));
    }
  };

  const columns = [
    {
      label: 'S.No',
      key: 'sno',
      width: 'w-14',
      render: (row, idx) => <span className="text-slate-400 font-mono text-xs">{idx + 1}</span>,
    },
    {
      label: 'Roll Number',
      key: 'rollNumber',
      sortable: true,
      render: (row) => (
        <span className="font-mono font-bold text-cerulean-400 bg-jet-800 px-2 py-0.5 rounded border border-jet-600">
          {row.rollNumber}
        </span>
      ),
    },
    {
      label: 'Student Name',
      key: 'name',
      sortable: true,
      render: (row) => <span className="font-semibold text-white">{row.name}</span>,
    },
    {
      label: 'Section & Year',
      key: 'section',
      sortable: true,
      render: (row) => (
        <div className="text-xs">
          <span className="font-bold text-slate-200">{row.section}</span>
          <span className="block text-[11px] text-slate-400">{row.academicYear}</span>
        </div>
      ),
    },
    {
      label: 'Contact Info',
      key: 'contact',
      render: (row) => (
        <div className="text-xs">
          <span className="text-slate-300 block">{row.email}</span>
          <span className="text-slate-400 text-[11px]">{row.phoneNumber || 'N/A'}</span>
        </div>
      ),
    },
    {
      label: 'Status',
      key: 'status',
      sortable: true,
      render: (row) => <Badge status={row.status} />,
    },
    {
      label: 'Actions',
      key: 'actions',
      align: 'right',
      render: (row) => (
        <div className="flex items-center justify-end gap-1.5">
          <button
            onClick={() => handleOpenEdit(row)}
            title="Edit Student"
            className="p-1.5 rounded-lg text-slate-300 hover:text-white bg-jet-800 hover:bg-jet-750 border border-jet-600"
          >
            <Edit2 className="w-3.5 h-3.5" />
          </button>

          <button
            onClick={() => handleResetPassword(row)}
            disabled={actionLoadingId === `reset-${row.id}`}
            title="Reset Password"
            className="p-1.5 rounded-lg text-amber-400 hover:text-amber-300 bg-amber-950/40 hover:bg-amber-950/70 border border-amber-600/40 disabled:opacity-50"
          >
            {actionLoadingId === `reset-${row.id}` ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <KeyRound className="w-3.5 h-3.5" />
            )}
          </button>

          <button
            onClick={() => handleToggleStatus(row)}
            disabled={actionLoadingId === `status-${row.id}`}
            title={row.status === 'Active' ? 'Deactivate Student Account' : 'Reactivate Student Account'}
            className={`p-1.5 rounded-lg border disabled:opacity-50 ${
              row.status === 'Active'
                ? 'text-amber-400 hover:text-amber-300 bg-amber-950/40 border-amber-600/40'
                : 'text-emerald-400 hover:text-emerald-300 bg-emerald-950/40 border-emerald-600/40'
            }`}
          >
            {actionLoadingId === `status-${row.id}` ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Power className="w-3.5 h-3.5" />
            )}
          </button>

          <button
            onClick={() => handleDeleteClick(row)}
            title="Permanently Delete Student"
            className="p-1.5 rounded-lg text-neonrose-400 hover:text-neonrose-300 bg-neonrose-950/40 hover:bg-neonrose-950/70 border border-neonrose-600/40"
          >
            <Trash2 className="w-3.5 h-3.5" />
          </button>
        </div>
      ),
    },
  ];

  const content = (
    <div className="space-y-6">
      {/* Top Filter Bar */}
      <div className="p-4 rounded-2xl bg-jet-900 border border-jet-700/60 shadow-card-dark flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-400">
            <Filter className="w-4 h-4 text-cerulean-400" />
            Filters:
          </div>

          {/* Academic Year Filter */}
          <select
            value={filterYear}
            onChange={(e) => setFilterYear(e.target.value)}
            className="px-3 py-1.5 bg-jet-800 border border-jet-600 rounded-xl text-xs text-slate-200 focus:outline-none focus:border-cerulean-500"
          >
            <option value="ALL">All Academic Years</option>
            {academicYears.map((ay) => (
              <option key={ay.id || ay.year} value={ay.year}>
                {ay.year}
              </option>
            ))}
          </select>

          {/* Section Filter */}
          <select
            value={filterSection}
            onChange={(e) => setFilterSection(e.target.value)}
            className="px-3 py-1.5 bg-jet-800 border border-jet-600 rounded-xl text-xs text-slate-200 focus:outline-none focus:border-cerulean-500"
          >
            <option value="ALL">All Sections</option>
            {sections.map((sec) => (
              <option key={sec.id} value={sec.sectionName}>
                {sec.sectionName} ({sec.academicYear})
              </option>
            ))}
          </select>

          {/* Account Status Filter */}
          <select
            value={filterStatus}
            onChange={(e) => setFilterStatus(e.target.value)}
            className="px-3 py-1.5 bg-jet-800 border border-jet-600 rounded-xl text-xs text-slate-200 focus:outline-none focus:border-cerulean-500"
          >
            <option value="ALL">All Statuses</option>
            <option value="Active">Active</option>
            <option value="Inactive">Inactive</option>
          </select>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {selectedStudentIds.length > 0 && (
            <button
              onClick={handleBulkDeleteClick}
              disabled={bulkDeleteModal.isLoading}
              className="px-3.5 py-2 rounded-xl bg-neonrose-950/60 hover:bg-neonrose-900/70 text-neonrose-300 border border-neonrose-500/50 text-xs sm:text-sm font-semibold flex items-center gap-2 transition-all disabled:opacity-50"
            >
              {bulkDeleteModal.isLoading ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <Trash2 className="w-4 h-4" />
              )}
              Delete Selected ({selectedStudentIds.length})
            </button>
          )}
          <button
            onClick={() => setExcelModalOpen(true)}
            className="px-3.5 py-2 rounded-xl bg-jet-850 hover:bg-jet-800 text-emerald-400 border border-emerald-500/30 text-xs sm:text-sm font-semibold flex items-center gap-2 transition-all shadow-card-dark"
          >
            <FileSpreadsheet className="w-4 h-4" />
            Excel Bulk Upload
          </button>
          <button
            onClick={handleOpenAdd}
            className="px-4 py-2 rounded-xl bg-cerulean-600 hover:bg-cerulean-500 text-white text-xs sm:text-sm font-semibold shadow-glow-cerulean/30 flex items-center gap-2 transition-all"
          >
            <Plus className="w-4 h-4" />
            Add Student
          </button>
        </div>
      </div>

      {/* Bulk Selection Action Bar */}
      {filteredStudents.length > 0 && (
        <div
          className={`px-4 py-2.5 rounded-xl border flex flex-wrap items-center justify-between gap-3 text-xs transition-all ${
            selectedStudentIds.length > 0
              ? 'bg-neonrose-950/25 border-neonrose-500/40 text-slate-200'
              : 'bg-jet-900/70 border-jet-700/60 text-slate-400'
          }`}
        >
          <div className="flex flex-wrap items-center gap-3">
            <span>
              {selectedStudentIds.length > 0 ? (
                <>
                  <strong className="text-white">{selectedStudentIds.length}</strong> of{' '}
                  <strong className="text-white">{filteredStudents.length}</strong> filtered students selected
                </>
              ) : (
                <>Select students using the table checkboxes or select all filtered students to bulk delete.</>
              )}
            </span>
          </div>
          <div className="flex items-center gap-2">
            {selectedStudentIds.length < filteredStudents.length && (
              <button
                type="button"
                onClick={handleSelectAllFiltered}
                className="px-3 py-1.5 rounded-lg bg-jet-800 hover:bg-jet-750 text-cerulean-300 border border-jet-600 font-medium transition-colors"
              >
                Select All ({filteredStudents.length})
              </button>
            )}
            {selectedStudentIds.length > 0 && (
              <>
                <button
                  type="button"
                  onClick={handleClearSelection}
                  className="px-3 py-1.5 rounded-lg bg-jet-800 hover:bg-jet-750 text-slate-300 border border-jet-600 font-medium transition-colors"
                >
                  Clear Selection
                </button>
                <button
                  type="button"
                  onClick={handleBulkDeleteClick}
                  disabled={bulkDeleteModal.isLoading}
                  className="px-3 py-1.5 rounded-lg bg-neonrose-600 hover:bg-neonrose-500 text-white font-semibold flex items-center gap-1.5 transition-colors disabled:opacity-50"
                >
                  {bulkDeleteModal.isLoading ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Trash2 className="w-3.5 h-3.5" />
                  )}
                  Bulk Delete ({selectedStudentIds.length})
                </button>
              </>
            )}
          </div>
        </div>
      )}

      {/* Student Data Table */}
      <DataTable
        columns={columns}
        data={filteredStudents}
        searchKey="rollNumber"
        searchPlaceholder="Search by Roll No, Student Name, Email, or Phone..."
        isLoading={loading}
        selectable={true}
        selectedIds={selectedStudentIds}
        onSelectionChange={setSelectedStudentIds}
        idKey="id"
      />

      {/* Add / Edit Student Modal */}
      <Modal
        isOpen={modalOpen}
        onClose={() => setModalOpen(false)}
        title={editingStudent ? 'Edit Student Profile' : 'Register New Student'}
        subtitle="Specify enrollment identification, class section, and contact info"
        maxWidth="max-w-lg"
      >
        <form onSubmit={handleSaveStudent} className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold text-slate-300 mb-1.5">
                Roll Number
              </label>
              <input
                type="text"
                required
                value={formData.rollNumber}
                onChange={(e) => setFormData({ ...formData, rollNumber: e.target.value })}
                placeholder="e.g. 23C524"
                className="w-full px-3.5 py-2 bg-jet-800 border border-jet-600 rounded-xl text-xs sm:text-sm text-white placeholder-slate-500 focus:outline-none focus:border-cerulean-500 uppercase font-mono"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-300 mb-1.5">
                Student Full Name
              </label>
              <input
                type="text"
                required
                value={formData.name}
                onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                placeholder="e.g. Bala Rajashekar"
                className="w-full px-3.5 py-2 bg-jet-800 border border-jet-600 rounded-xl text-xs sm:text-sm text-white placeholder-slate-500 focus:outline-none focus:border-cerulean-500"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold text-slate-300 mb-1.5">
                Email ID
              </label>
              <input
                type="email"
                required
                value={formData.email}
                onChange={(e) => setFormData({ ...formData, email: e.target.value })}
                placeholder="e.g. 23c524@college.edu"
                className="w-full px-3.5 py-2 bg-jet-800 border border-jet-600 rounded-xl text-xs sm:text-sm text-white placeholder-slate-500 focus:outline-none focus:border-cerulean-500"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-300 mb-1.5">
                Phone Number
              </label>
              <input
                type="tel"
                value={formData.phoneNumber}
                onChange={(e) => setFormData({ ...formData, phoneNumber: e.target.value })}
                placeholder="e.g. 9876543210"
                className="w-full px-3.5 py-2 bg-jet-800 border border-jet-600 rounded-xl text-xs sm:text-sm text-white placeholder-slate-500 focus:outline-none focus:border-cerulean-500"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold text-slate-300 mb-1.5">
                Academic Year
              </label>
              <select
                value={formData.academicYear}
                onChange={(e) => setFormData({ ...formData, academicYear: e.target.value })}
                className="w-full px-3.5 py-2 bg-jet-800 border border-jet-600 rounded-xl text-xs sm:text-sm text-white focus:outline-none focus:border-cerulean-500"
              >
                <option value="2025-2026">2025-2026</option>
                <option value="2026-2027">2026-2027</option>
                <option value="2024-2025">2024-2025</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-300 mb-1.5">
                Assigned Section
              </label>
              <select
                value={formData.section}
                onChange={(e) => setFormData({ ...formData, section: e.target.value })}
                className="w-full px-3.5 py-2 bg-jet-800 border border-jet-600 rounded-xl text-xs sm:text-sm text-white focus:outline-none focus:border-cerulean-500"
              >
                {sections.map((sec) => (
                  <option key={sec.id} value={sec.sectionName}>
                    {sec.sectionName} ({sec.status})
                  </option>
                ))}
              </select>
            </div>
          </div>

          {!editingStudent && (
            <div>
              <label className="block text-xs font-semibold text-slate-300 mb-1.5">
                Initial Password (Auto-provisioned)
              </label>
              <div className="relative">
                <input
                  type={showPassword ? 'text' : 'password'}
                  required
                  value={formData.initialPassword}
                  onChange={(e) => setFormData({ ...formData, initialPassword: e.target.value })}
                  className="w-full pl-3.5 pr-10 py-2 bg-jet-800 border border-jet-600 rounded-xl text-xs sm:text-sm text-amber-300 font-mono focus:outline-none focus:border-cerulean-500"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword(!showPassword)}
                  className="absolute inset-y-0 right-0 pr-3 flex items-center text-slate-400 hover:text-slate-200 transition-colors"
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                >
                  {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </div>
          )}

          <div className="flex items-center justify-end gap-3 pt-3 border-t border-jet-750">
            <button
              type="button"
              disabled={saving}
              onClick={() => setModalOpen(false)}
              className="px-4 py-2 rounded-xl text-xs sm:text-sm text-slate-300 bg-jet-800 hover:bg-jet-750 border border-jet-600 disabled:opacity-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="px-5 py-2 rounded-xl bg-cerulean-600 hover:bg-cerulean-500 text-white text-xs sm:text-sm font-semibold shadow-glow-cerulean/30 flex items-center gap-2 disabled:opacity-50"
            >
              {saving ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin" />
                  <span>Saving...</span>
                </>
              ) : editingStudent ? (
                'Save Changes'
              ) : (
                'Register Student'
              )}
            </button>
          </div>
        </form>
      </Modal>

      {/* Set / Confirm Student Password Modal */}
      <Modal
        isOpen={resetModal.isOpen}
        onClose={() => {
          if (!resetModal.isLoading) {
            setResetModal({
              isOpen: false,
              student: null,
              newPassword: '',
              confirmPassword: '',
              showNewPassword: false,
              showConfirmPassword: false,
              isLoading: false,
              error: '',
            });
          }
        }}
        title="Reset Student Password"
        subtitle={
          resetModal.student
            ? `Set a new password for ${resetModal.student.name || resetModal.student.studentName || 'Student'} (${resetModal.student.rollNumber})`
            : ''
        }
        maxWidth="max-w-md"
      >
        <form onSubmit={handleConfirmResetPassword} className="space-y-4">
          {resetModal.error && (
            <div className="p-3 rounded-xl bg-neonrose-950/50 border border-neonrose-500/40 text-xs text-neonrose-200">
              {resetModal.error}
            </div>
          )}

          <div>
            <label className="block text-xs font-semibold text-slate-300 mb-1.5">
              Set Password
            </label>
            <div className="relative">
              <input
                type={resetModal.showNewPassword ? 'text' : 'password'}
                required
                minLength={6}
                disabled={resetModal.isLoading}
                value={resetModal.newPassword}
                onChange={(e) =>
                  setResetModal((prev) => ({
                    ...prev,
                    newPassword: e.target.value,
                    error: '',
                  }))
                }
                placeholder="Enter new password (min. 6 characters)"
                className="w-full pl-3.5 pr-10 py-2 bg-jet-800 border border-jet-600 rounded-xl text-xs sm:text-sm text-white placeholder-slate-500 focus:outline-none focus:border-cerulean-500 disabled:opacity-60"
              />
              <button
                type="button"
                onClick={() =>
                  setResetModal((prev) => ({
                    ...prev,
                    showNewPassword: !prev.showNewPassword,
                  }))
                }
                className="absolute inset-y-0 right-0 pr-3 flex items-center text-slate-400 hover:text-slate-200 transition-colors"
                aria-label={resetModal.showNewPassword ? 'Hide password' : 'Show password'}
              >
                {resetModal.showNewPassword ? (
                  <EyeOff className="w-4 h-4" />
                ) : (
                  <Eye className="w-4 h-4" />
                )}
              </button>
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-300 mb-1.5">
              Confirm Password
            </label>
            <div className="relative">
              <input
                type={resetModal.showConfirmPassword ? 'text' : 'password'}
                required
                minLength={6}
                disabled={resetModal.isLoading}
                value={resetModal.confirmPassword}
                onChange={(e) =>
                  setResetModal((prev) => ({
                    ...prev,
                    confirmPassword: e.target.value,
                    error: '',
                  }))
                }
                placeholder="Re-enter new password"
                className="w-full pl-3.5 pr-10 py-2 bg-jet-800 border border-jet-600 rounded-xl text-xs sm:text-sm text-white placeholder-slate-500 focus:outline-none focus:border-cerulean-500 disabled:opacity-60"
              />
              <button
                type="button"
                onClick={() =>
                  setResetModal((prev) => ({
                    ...prev,
                    showConfirmPassword: !prev.showConfirmPassword,
                  }))
                }
                className="absolute inset-y-0 right-0 pr-3 flex items-center text-slate-400 hover:text-slate-200 transition-colors"
                aria-label={resetModal.showConfirmPassword ? 'Hide password' : 'Show password'}
              >
                {resetModal.showConfirmPassword ? (
                  <EyeOff className="w-4 h-4" />
                ) : (
                  <Eye className="w-4 h-4" />
                )}
              </button>
            </div>
          </div>

          <div className="flex items-center justify-end gap-3 pt-3 border-t border-jet-750">
            <button
              type="button"
              disabled={resetModal.isLoading}
              onClick={() =>
                setResetModal({
                  isOpen: false,
                  student: null,
                  newPassword: '',
                  confirmPassword: '',
                  showNewPassword: false,
                  showConfirmPassword: false,
                  isLoading: false,
                  error: '',
                })
              }
              className="px-4 py-2 rounded-xl text-xs sm:text-sm text-slate-300 bg-jet-800 hover:bg-jet-750 border border-jet-600 disabled:opacity-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={resetModal.isLoading}
              className="px-5 py-2 rounded-xl bg-cerulean-600 hover:bg-cerulean-500 text-white text-xs sm:text-sm font-semibold shadow-glow-cerulean/30 flex items-center gap-2 disabled:opacity-50"
            >
              {resetModal.isLoading ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin" />
                  <span>Updating...</span>
                </>
              ) : (
                <span>Update Password</span>
              )}
            </button>
          </div>
        </form>
      </Modal>

      {/* Excel Bulk Upload with Row Errors */}
      <ExcelUploadModal
        isOpen={excelModalOpen}
        onClose={() => setExcelModalOpen(false)}
        type="students"
        title="Bulk Student Import (Excel / CSV)"
        importServiceCall={studentsApi.importStudentsBulk}
        onImportSuccess={(count) => {
          toast.success(`Successfully imported ${count} students!`);
          loadData();
        }}
      />

      {/* Delete Confirmation Modal (Requirement 13) */}
      <ConfirmModal
        isOpen={deleteModal.isOpen}
        onClose={() => setDeleteModal({ isOpen: false, student: null, isLoading: false })}
        onConfirm={handleConfirmDelete}
        actionType="delete"
        itemName={deleteModal.student ? `${deleteModal.student.name} (${deleteModal.student.rollNumber})` : ''}
        consequences={[
          `Permanent deletion of student record "${deleteModal.student?.name}".`,
          'Their student credentials, account access, and enrolled submissions will be erased.',
          'This action is irreversible.',
        ]}
        isLoading={deleteModal.isLoading}
      />

      {/* Bulk Delete Confirmation Modal */}
      <ConfirmModal
        isOpen={bulkDeleteModal.isOpen}
        onClose={() => setBulkDeleteModal({ isOpen: false, isLoading: false })}
        onConfirm={handleConfirmBulkDelete}
        actionType="delete"
        title="Destructive Action: Bulk Delete Students"
        itemName={`${selectedStudentIds.length} Selected Student${selectedStudentIds.length === 1 ? '' : 's'}`}
        consequences={[
          `Permanent deletion of ${selectedStudentIds.length} selected student record${selectedStudentIds.length === 1 ? '' : 's'}.`,
          'All selected student credentials, portal logins, and conference applications will be permanently removed.',
          'This action cannot be undone.',
        ]}
        confirmText={`Confirm Delete (${selectedStudentIds.length})`}
        isLoading={bulkDeleteModal.isLoading}
      />
    </div>
  );

  if (isCoordinatorScope) {
    return content;
  }

  return (
    <DashboardLayout
      title="Student Directory & Enrollment"
      subtitle="Comprehensive roster management, Excel bulk provisioning, section assignment, and password control"
    >
      {content}
    </DashboardLayout>
  );
};
