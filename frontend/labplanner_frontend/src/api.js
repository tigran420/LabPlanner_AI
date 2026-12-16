async function request(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (options.body && !(options.body instanceof FormData)) {
    headers['Content-Type'] = 'application/json';
  }

  let response;
  try {
    response = await fetch(path, { ...options, headers });
  } catch {
    throw new Error('Не удалось связаться с backend. Проверьте, запущен ли FastAPI на порту 8001.');
  }

  const contentType = response.headers.get('content-type') || '';
  const payload = contentType.includes('application/json')
    ? await response.json().catch(() => null)
    : await response.text().catch(() => '');

  if (!response.ok) {
    const detail = typeof payload === 'string'
      ? payload
      : payload?.detail || payload?.message || `HTTP ${response.status}`;
    throw new Error(Array.isArray(detail) ? detail.map((item) => item.msg || JSON.stringify(item)).join('; ') : String(detail));
  }

  return payload;
}

export function getStudyPlan(studentId, semesterId) {
  return request(`/api/students/${encodeURIComponent(studentId)}/semesters/${encodeURIComponent(semesterId)}/study-plan`);
}

export function generateStudyPlan(studentId, semesterId) {
  return request(`/api/students/${encodeURIComponent(studentId)}/semesters/${encodeURIComponent(semesterId)}/study-plan/generate`, {
    method: 'POST',
  });
}

export function updateLabProgress(studentId, semesterId, labId, completed) {
  return request(`/api/students/${encodeURIComponent(studentId)}/semesters/${encodeURIComponent(semesterId)}/labs/${encodeURIComponent(labId)}/progress`, {
    method: 'PATCH',
    body: JSON.stringify({ completed }),
  });
}

export function updateRemainingLessons(studentId, semesterId, remainingLessons) {
  return request(`/api/students/${encodeURIComponent(studentId)}/semesters/${encodeURIComponent(semesterId)}`, {
    method: 'PATCH',
    body: JSON.stringify({ remaining_lessons: remainingLessons }),
  });
}


export function getSubjects(studentId, semesterId) {
  return request(`/api/students/${encodeURIComponent(studentId)}/semesters/${encodeURIComponent(semesterId)}/subjects`);
}

export function createSubject(studentId, semesterId, subject) {
  return request(`/api/students/${encodeURIComponent(studentId)}/semesters/${encodeURIComponent(semesterId)}/subjects`, {
    method: 'POST',
    body: JSON.stringify(subject),
  });
}

export function getMaterials(studentId, subjectId) {
  return request(`/api/students/${encodeURIComponent(studentId)}/subjects/${encodeURIComponent(subjectId)}/materials`);
}

export function uploadMaterial(studentId, subjectId, file) {
  const formData = new FormData();
  formData.append('file', file);
  return request(`/api/students/${encodeURIComponent(studentId)}/subjects/${encodeURIComponent(subjectId)}/materials`, {
    method: 'POST',
    body: formData,
  });
}

export function getMaterialText(studentId, subjectId, materialId) {
  return request(`/api/students/${encodeURIComponent(studentId)}/subjects/${encodeURIComponent(subjectId)}/materials/${encodeURIComponent(materialId)}/text`);
}

export function previewLabDrafts(studentId, subjectId, materialId) {
  return request(`/api/students/${encodeURIComponent(studentId)}/subjects/${encodeURIComponent(subjectId)}/materials/${encodeURIComponent(materialId)}/lab-drafts`);
}

export function confirmLabDrafts(studentId, subjectId, materialId, labs) {
  return request(`/api/students/${encodeURIComponent(studentId)}/subjects/${encodeURIComponent(subjectId)}/materials/${encodeURIComponent(materialId)}/lab-drafts/confirm`, {
    method: 'POST',
    body: JSON.stringify({ labs }),
  });
}

export function getSavedLabs(studentId, subjectId) {
  return request(`/api/students/${encodeURIComponent(studentId)}/subjects/${encodeURIComponent(subjectId)}/labs`);
}

export function analyzeLab(studentId, subjectId, materialId, labNumber) {
  return request(
    `/api/students/${encodeURIComponent(studentId)}/subjects/${encodeURIComponent(subjectId)}/materials/${encodeURIComponent(materialId)}/labs/${encodeURIComponent(labNumber)}/ai-analysis`,
    { method: 'POST' },
  );
}


export function confirmAiAnalysis(studentId, subjectId, materialId, labNumber, payload) {
  return request(
    `/api/students/${encodeURIComponent(studentId)}/subjects/${encodeURIComponent(subjectId)}/materials/${encodeURIComponent(materialId)}/labs/${encodeURIComponent(labNumber)}/ai-analysis/confirm`,
    { method: 'POST', body: JSON.stringify(payload) },
  );
}

export function getSavedAiAnalysis(studentId, subjectId, labNumber) {
  return request(
    `/api/students/${encodeURIComponent(studentId)}/subjects/${encodeURIComponent(subjectId)}/labs/${encodeURIComponent(labNumber)}/ai-analysis`,
  );
}
