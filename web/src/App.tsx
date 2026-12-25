import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Toaster } from 'sonner'
import { AppShell } from '@/components/AppShell'
import HomePage from '@/pages/Home'
import EpisodePage from '@/pages/Episode'
import SettingsPage from '@/pages/Settings'
import ReviewPage from '@/pages/Review'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
      staleTime: 4000,
    },
  },
})

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          <Route element={<AppShell />}>
            <Route path="/" element={<HomePage />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="/review" element={<ReviewPage />} />
          </Route>
          <Route path="/episodes/:id" element={<EpisodePage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
      <Toaster
        position="top-center"
        toastOptions={{
          style: {
            background: '#fffdf8',
            color: '#211c16',
            border: '1px solid #e4dac8',
            borderRadius: '16px',
            boxShadow: '0 18px 40px -18px rgba(48, 36, 20, 0.3)',
            fontFamily: 'inherit',
          },
        }}
      />
    </QueryClientProvider>
  )
}
