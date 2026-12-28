import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, Navigate, RouterProvider } from 'react-router'
import './index.css'
import { Calculator } from './pages/Calculator'
import { Filing } from './pages/Filing'
import { Filings } from './pages/Filings'
import { NotFound } from './pages/NotFound'
import { SystemStatus } from './pages/SystemStatus'
import { Shell } from './Shell'

const router = createBrowserRouter([
  {
    element: <Shell />,
    children: [
      { index: true, element: <Navigate to="/filings" replace /> },
      { path: 'filings', element: <Filings /> },
      { path: 'filings/:id', element: <Filing /> },
      { path: 'calculator', element: <Calculator /> },
      { path: 'status', element: <SystemStatus /> },
      { path: '*', element: <NotFound /> },
    ],
  },
])

const queryClient = new QueryClient({ defaultOptions: { queries: { retry: 1 } } })

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
)
