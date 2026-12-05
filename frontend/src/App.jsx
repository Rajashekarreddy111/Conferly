import React, { useEffect, lazy, Suspense } from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { App as CapacitorApp } from '@capacitor/app';
import { AuthProvider, useAuth } from './context/AuthContext';
import { ToastProvider } from './context/ToastContext';
import { isNativeAndroidApp } from './api/apiClient';

// Keep LoginPage eager for instant initial load
import { LoginPage } from './pages/auth/LoginPage';

const lazyPage = (importer, exportName) =>
  lazy(() => importer().then((mod) => ({ default: mod[exportName] })));

// Auth Secondary Pages
const ForgotPasswordPage = lazyPage(() => import('./pages/auth/ForgotPasswordPage'), 'ForgotPasswordPage');
const ResetPasswordPage = lazyPage(() => import('./pages/auth/ResetPasswordPage'), 'ResetPasswordPage');

// Admin Pages
const AdminDashboard = lazyPage(() => import('./pages/admin/AdminDashboard'), 'AdminDashboard');
const ManageSections = lazyPage(() => import('./pages/admin/ManageSections'), 'ManageSections');
const ManageCoordinators = lazyPage(() => import('./pages/admin/ManageCoordinators'), 'ManageCoordinators');
const ManageStudentsAdmin = lazyPage(() => import('./pages/admin/ManageStudentsAdmin'), 'ManageStudentsAdmin');
const ManageConferencesAdmin = lazyPage(() => import('./pages/admin/ManageConferencesAdmin'), 'ManageConferencesAdmin');
const ApplicationReports = lazyPage(() => import('./pages/admin/ApplicationReports'), 'ApplicationReports');
const AdminSettings = lazyPage(() => import('./pages/admin/AdminSettings'), 'AdminSettings');

// Coordinator Pages
const CoordinatorDashboard = lazyPage(() => import('./pages/coordinator/CoordinatorDashboard'), 'CoordinatorDashboard');
const ManageStudentsCoord = lazyPage(() => import('./pages/coordinator/ManageStudentsCoord'), 'ManageStudentsCoord');
const ManageConferencesCoord = lazyPage(() => import('./pages/coordinator/ManageConferencesCoord'), 'ManageConferencesCoord');
const ConferenceTracking = lazyPage(() => import('./pages/coordinator/ConferenceTracking'), 'ConferenceTracking');
const StudentTracking = lazyPage(() => import('./pages/coordinator/StudentTracking'), 'StudentTracking');
const CoordinatorProfile = lazyPage(() => import('./pages/coordinator/CoordinatorProfile'), 'CoordinatorProfile');

// Student Pages
const StudentDashboard = lazyPage(() => import('./pages/student/StudentDashboard'), 'StudentDashboard');
const AllConferences = lazyPage(() => import('./pages/student/AllConferences'), 'AllConferences');
const MyApplications = lazyPage(() => import('./pages/student/MyApplications'), 'MyApplications');
const StudentProfile = lazyPage(() => import('./pages/student/StudentProfile'), 'StudentProfile');
const BasePaperTitle = lazyPage(() => import('./pages/student/BasePaperTitle'), 'BasePaperTitle');

// Shared Paper Management Pages
const PaperTitleTracking = lazyPage(() => import('./pages/coordinator/PaperTitleTracking'), 'PaperTitleTracking');
const FindRelatedPapers = lazyPage(() => import('./pages/coordinator/FindRelatedPapers'), 'FindRelatedPapers');
const TeamManagement = lazyPage(() => import('./pages/shared/TeamManagement'), 'TeamManagement');

import { LoadingSpinner } from './components/common/LoadingSpinner';

// Protected Route Guard
const ProtectedRoute = ({ children, allowedRoles }) => {
  const { user, isAuthenticated, loading } = useAuth();

  if (loading) {
    return (
      <div className="min-h-screen bg-jet-950 flex items-center justify-center">
        <LoadingSpinner text="Authenticating user session..." />
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }

  const isCoord = user?.role === 'coordinator' || user?.role === 'mentor';
  const hasAccess = !allowedRoles || allowedRoles.some((r) => r === user?.role || (r === 'coordinator' && isCoord));

  if (!hasAccess) {
    // Redirect to user's permitted home
    if (user?.role === 'admin') return <Navigate to="/admin/dashboard" replace />;
    if (isCoord) return <Navigate to="/coordinator/dashboard" replace />;
    return <Navigate to="/student/dashboard" replace />;
  }

  return children;
};

// Root index redirector
const RootRedirect = () => {
  const { user, isAuthenticated, loading } = useAuth();

  if (loading) {
    return (
      <div className="min-h-screen bg-jet-950 flex items-center justify-center">
        <LoadingSpinner text="Initializing portal..." />
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }

  const isCoord = user?.role === 'coordinator' || user?.role === 'mentor';
  if (user?.role === 'admin') return <Navigate to="/admin/dashboard" replace />;
  if (isCoord) return <Navigate to="/coordinator/dashboard" replace />;
  return <Navigate to="/student/dashboard" replace />;
};

function App() {
  useEffect(() => {
    if (!isNativeAndroidApp()) return;
    let listenerHandle = null;
    CapacitorApp.addListener('backButton', ({ canGoBack }) => {
      const path = window.location.pathname;
      const isRootRoute =
        path === '/' ||
        path === '/login' ||
        path === '/student/dashboard' ||
        path === '/coordinator/dashboard' ||
        path === '/admin/dashboard';

      if (canGoBack && !isRootRoute) {
        window.history.back();
      } else {
        CapacitorApp.exitApp();
      }
    }).then((handle) => {
      listenerHandle = handle;
    });

    return () => {
      if (listenerHandle) {
        listenerHandle.remove();
      }
    };
  }, []);

  return (
    <AuthProvider>
      <ToastProvider>
        <BrowserRouter>
          <Suspense
            fallback={
              <div className="min-h-screen bg-jet-950 flex items-center justify-center">
                <LoadingSpinner text="Loading view..." />
              </div>
            }
          >
            <Routes>
            {/* Root */}
            <Route path="/" element={<RootRedirect />} />

            {/* Shared Authentication Routes */}
            <Route path="/login" element={<LoginPage />} />
            <Route path="/forgot-password" element={<ForgotPasswordPage />} />
            <Route path="/reset-password" element={<ResetPasswordPage />} />

            {/* 1. Admin Routes (7 Pages) */}
            <Route
              path="/admin/dashboard"
              element={
                <ProtectedRoute allowedRoles={['admin']}>
                  <AdminDashboard />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin/sections"
              element={
                <ProtectedRoute allowedRoles={['admin']}>
                  <ManageSections />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin/coordinators"
              element={
                <ProtectedRoute allowedRoles={['admin']}>
                  <ManageCoordinators />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin/students"
              element={
                <ProtectedRoute allowedRoles={['admin']}>
                  <ManageStudentsAdmin />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin/conferences"
              element={
                <ProtectedRoute allowedRoles={['admin']}>
                  <ManageConferencesAdmin />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin/reports"
              element={
                <ProtectedRoute allowedRoles={['admin']}>
                  <ApplicationReports />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin/settings"
              element={
                <ProtectedRoute allowedRoles={['admin']}>
                  <AdminSettings />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin/paper-tracking"
              element={
                <ProtectedRoute allowedRoles={['admin']}>
                  <PaperTitleTracking />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin/find-papers"
              element={
                <ProtectedRoute allowedRoles={['admin']}>
                  <FindRelatedPapers />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin/team-management"
              element={
                <ProtectedRoute allowedRoles={['admin']}>
                  <TeamManagement />
                </ProtectedRoute>
              }
            />

            {/* 2. Coordinator Routes */}
            <Route
              path="/coordinator/dashboard"
              element={
                <ProtectedRoute allowedRoles={['coordinator']}>
                  <CoordinatorDashboard />
                </ProtectedRoute>
              }
            />
            <Route
              path="/coordinator/students"
              element={
                <ProtectedRoute allowedRoles={['coordinator']}>
                  <ManageStudentsCoord />
                </ProtectedRoute>
              }
            />
            <Route
              path="/coordinator/conferences"
              element={
                <ProtectedRoute allowedRoles={['coordinator']}>
                  <ManageConferencesCoord />
                </ProtectedRoute>
              }
            />
            <Route
              path="/coordinator/conference-tracking"
              element={
                <ProtectedRoute allowedRoles={['coordinator']}>
                  <ConferenceTracking />
                </ProtectedRoute>
              }
            />
            <Route
              path="/coordinator/student-tracking"
              element={
                <ProtectedRoute allowedRoles={['coordinator']}>
                  <StudentTracking />
                </ProtectedRoute>
              }
            />
            <Route
              path="/coordinator/paper-tracking"
              element={
                <ProtectedRoute allowedRoles={['coordinator']}>
                  <PaperTitleTracking />
                </ProtectedRoute>
              }
            />
            <Route
              path="/coordinator/find-papers"
              element={
                <ProtectedRoute allowedRoles={['coordinator']}>
                  <FindRelatedPapers />
                </ProtectedRoute>
              }
            />
            <Route
              path="/coordinator/profile"
              element={
                <ProtectedRoute allowedRoles={['coordinator']}>
                  <CoordinatorProfile />
                </ProtectedRoute>
              }
            />
            <Route
              path="/coordinator/team-management"
              element={
                <ProtectedRoute allowedRoles={['coordinator']}>
                  <TeamManagement />
                </ProtectedRoute>
              }
            />

            {/* 3. Student Routes */}
            <Route
              path="/student/dashboard"
              element={
                <ProtectedRoute allowedRoles={['student']}>
                  <StudentDashboard />
                </ProtectedRoute>
              }
            />
            <Route
              path="/student/team-management"
              element={
                <ProtectedRoute allowedRoles={['student']}>
                  <TeamManagement />
                </ProtectedRoute>
              }
            />
            <Route
              path="/student/base-paper"
              element={
                <ProtectedRoute allowedRoles={['student']}>
                  <BasePaperTitle />
                </ProtectedRoute>
              }
            />
            <Route
              path="/student/conferences"
              element={
                <ProtectedRoute allowedRoles={['student']}>
                  <AllConferences />
                </ProtectedRoute>
              }
            />
            <Route
              path="/student/applications"
              element={
                <ProtectedRoute allowedRoles={['student']}>
                  <MyApplications />
                </ProtectedRoute>
              }
            />
            <Route
              path="/student/profile"
              element={
                <ProtectedRoute allowedRoles={['student']}>
                  <StudentProfile />
                </ProtectedRoute>
              }
            />

            {/* Fallback */}
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
          </Suspense>
        </BrowserRouter>
      </ToastProvider>
    </AuthProvider>
  );
}

export default App;
