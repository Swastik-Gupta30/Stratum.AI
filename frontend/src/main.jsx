import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, RouterProvider } from 'react-router'
import './index.css'
import { SignedIn } from './components/SignedIn'
import { Accuracy } from './pages/Accuracy'
import { Calculator } from './pages/Calculator'
import { Filing } from './pages/Filing'
import { Filings } from './pages/Filings'
import { Home } from './pages/Home'
import { Lessons } from './pages/Lessons'
import { NotFound } from './pages/NotFound'
import { SystemStatus } from './pages/SystemStatus'
import { Shell } from './Shell'

const router = createBrowserRouter([
  {
    element: <Shell />,
    children: [
      { index: true, element: <Home /> },
      {
        element: <SignedIn />,
        children: [
          { path: 'filings', element: <Filings /> },
          { path: 'filings/:id', element: <Filing /> },
          { path: 'lessons', element: <Lessons /> },
        ],
      },
      { path: 'calculator', element: <Calculator /> },
      { path: 'accuracy', element: <Accuracy /> },
      { path: 'status', element: <SystemStatus /> },
      { path: '*', element: <NotFound /> },
    ],
  },
])

// When a session has ended, the next answer from the server is 401: show the sign-in form.
function onError(error) {
  if (error.status === 401) {
    queryClient.setQueryData(['session'], { user: null, accounts_exist: true })
  }
}

const queryClient = new QueryClient({
  queryCache: new QueryCache({ onError }),
  mutationCache: new MutationCache({ onError }),
  defaultOptions: {
    // Asking again only helps if the server was unreachable or broke.
    queries: { retry: (failures, error) => failures < 1 && !(error.status < 500) },
  },
})

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
)
