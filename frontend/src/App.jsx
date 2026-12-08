import { Navigate, Route, Routes } from 'react-router-dom'
import DashboardLayout from './components/DashboardLayout'
import FullPageSpinner from './components/FullPageSpinner'
import ProtectedRoute from './components/ProtectedRoute'
import PublicOnlyRoute from './components/PublicOnlyRoute'
import { AuthProvider } from './context/AuthContext'
import { ThemeProvider } from './context/ThemeContext'
import { UserDataProvider } from './context/UserDataContext'
import { useAuth } from './hooks/useAuth'
import AnalysisDetailPage from './pages/AnalysisDetailPage'
import AnalysisHistoryPage from './pages/AnalysisHistoryPage'
import AnalyzePage from './pages/AnalyzePage'
import CareerRecommendationsPage from './pages/CareerRecommendationsPage'
import DashboardPage from './pages/DashboardPage'
import LoginPage from './pages/LoginPage'
import ProfilePage from './pages/ProfilePage'
import RegisterPage from './pages/RegisterPage'
import ReportsPage from './pages/ReportsPage'
import ResetPasswordPage from './pages/ResetPasswordPage'
import SettingsPage from './pages/SettingsPage'

function RootRedirect() {
  const { user, loading } = useAuth()
  if (loading) return <FullPageSpinner />
  return <Navigate to={user ? '/dashboard' : '/login'} replace />
}

export default function App() {
  return (
    <ThemeProvider>
      <AuthProvider>
        <UserDataProvider>
          <Routes>
            <Route path="/" element={<RootRedirect />} />

            {/* Signed-in users are redirected away from these. */}
            <Route element={<PublicOnlyRoute />}>
              <Route path="/login" element={<LoginPage />} />
              <Route path="/register" element={<RegisterPage />} />
            </Route>

            {/* Public; also shows the "new password" step after the emailed link is opened. */}
            <Route path="/reset-password" element={<ResetPasswordPage />} />

            {/* Signed-in users only. All workspace routes share the sidebar layout. */}
            <Route element={<ProtectedRoute />}>
              <Route element={<DashboardLayout />}>
                <Route path="/dashboard" element={<DashboardPage />} />
                <Route path="/analyze" element={<AnalyzePage />} />
                <Route path="/analyses" element={<AnalysisHistoryPage />} />
                <Route path="/analyses/:id" element={<AnalysisDetailPage />} />
                <Route path="/reports" element={<ReportsPage />} />
                <Route path="/career" element={<CareerRecommendationsPage />} />
                <Route path="/profile" element={<ProfilePage />} />
                <Route path="/settings" element={<SettingsPage />} />
              </Route>
            </Route>

            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </UserDataProvider>
      </AuthProvider>
    </ThemeProvider>
  )
}
