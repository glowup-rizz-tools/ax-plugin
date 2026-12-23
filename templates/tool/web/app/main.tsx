// 화면의 시작점
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './App';
import './styles.css';

const root = document.getElementById('root');
if (!root) throw new Error('index.html 에 root 가 없습니다');
createRoot(root).render(<StrictMode><App /></StrictMode>);
