import { Navigate, Route, Routes } from 'react-router-dom'
import Home, { Splash } from './pages/Home'
import LanguageSelect from './pages/LanguageSelect'
import Result from './pages/Result'
import WordDetails from './pages/WordDetails'
import { Handwriting, HandwritingResult, ImagePage, Voice } from './pages/Inputs'
import { Dictionary, DictionaryEntry, Favorites, Rerun, Review, SettingsPage } from './pages/Library'
import Dashboard from './pages/Dashboard'
import { Toasts } from './components/ui'
import InputCheckDialog from './components/InputCheckDialog'

export default function App() {
  const started = localStorage.getItem('al.started') === '1'
  return (
    <>
      <Routes>
        <Route path="/" element={started ? <Navigate to="/home" replace /> : <Splash />} />
        <Route path="/welcome" element={<Splash />} />
        <Route path="/home" element={<Home />} />
        <Route path="/select/:which" element={<LanguageSelect />} />
        <Route path="/result/:id" element={<Result />} />
        <Route path="/rerun" element={<Rerun />} />
        <Route path="/word" element={<WordDetails />} />
        <Route path="/voice" element={<Voice />} />
        <Route path="/image" element={<ImagePage />} />
        <Route path="/handwriting" element={<Handwriting />} />
        <Route path="/handwriting/result" element={<HandwritingResult />} />
        <Route path="/favorites" element={<Favorites />} />
        <Route path="/review" element={<Review />} />
        <Route path="/dictionary" element={<Dictionary />} />
        <Route path="/dictionary/:id" element={<DictionaryEntry />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="/dashboard" element={<Dashboard />} />
        <Route path="*" element={<Navigate to="/home" replace />} />
      </Routes>
      <Toasts />
      <InputCheckDialog />
    </>
  )
}
