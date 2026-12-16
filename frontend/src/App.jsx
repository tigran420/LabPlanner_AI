import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  generateStudyPlan,
  getStudyPlan,
  updateLabProgress,
  updateRemainingLessons,
  getSubjects,
  createSubject,
  getMaterials,
  uploadMaterial,
  getMaterialText,
  previewLabDrafts,
  confirmLabDrafts,
  getSavedLabs,
  analyzeLab,
  confirmAiAnalysis,
  getSavedAiAnalysis,
} from './api.js';

const DEFAULT_STUDENT_ID = import.meta.env.VITE_DEFAULT_STUDENT_ID || '';
const DEFAULT_SEMESTER_ID = import.meta.env.VITE_DEFAULT_SEMESTER_ID || '';

function formatDate(value) {
  if (!value) return 'Ещё не сформирован';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return 'Дата не указана';
  return new Intl.DateTimeFormat('ru-RU', {
    day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit',
  }).format(date);
}

function shortId(value) {
  if (!value) return '—';
  return `${value.slice(0, 8)}…${value.slice(-4)}`;
}

// Сравниваем только те лабораторные, которые уже отмечены выполненными.
// Порядок рекомендации берётся из recommendedPlan, фактический — из actualOrder.
function buildSequenceComparison(recommendedPlan, actualOrder) {
  const recommendationIndex = new Map(
    (Array.isArray(recommendedPlan) ? recommendedPlan : [])
      .filter((lab) => lab && lab.id !== undefined && lab.id !== null)
      .map((lab, index) => [String(lab.id), index]),
  );

  const actualItems = (Array.isArray(actualOrder) ? actualOrder : [])
    .filter((lab) => lab && lab.id !== undefined && lab.id !== null
      && recommendationIndex.has(String(lab.id)));

  const recommendedCompleted = [...actualItems].sort(
    (left, right) => recommendationIndex.get(String(left.id))
      - recommendationIndex.get(String(right.id)),
  );
  const recommendedRank = new Map(
    recommendedCompleted.map((lab, index) => [String(lab.id), index + 1]),
  );

  let inversions = 0;
  for (let left = 0; left < actualItems.length; left += 1) {
    for (let right = left + 1; right < actualItems.length; right += 1) {
      if (recommendedRank.get(String(actualItems[left].id))
        > recommendedRank.get(String(actualItems[right].id))) {
        inversions += 1;
      }
    }
  }

  const totalPairs = actualItems.length * (actualItems.length - 1) / 2;
  return {
    items: actualItems.map((lab, index) => ({
      lab,
      actualPosition: index + 1,
      recommendedPosition: recommendedRank.get(String(lab.id)),
    })),
    totalPairs,
    inversions,
    alignedPairs: totalPairs - inversions,
  };
}

function App() {
  const [studentId, setStudentId] = useState(DEFAULT_STUDENT_ID);
  const [semesterId, setSemesterId] = useState(DEFAULT_SEMESTER_ID);
  const [planData, setPlanData] = useState(null);
  const [remainingInput, setRemainingInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [savingLessons, setSavingLessons] = useState(false);
  const [busyLabId, setBusyLabId] = useState(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [showSettings, setShowSettings] = useState(false);
  const [activePage, setActivePage] = useState('plan');
  const [subjects, setSubjects] = useState([]);
  const [subjectsLoading, setSubjectsLoading] = useState(false);
  const [creatingSubject, setCreatingSubject] = useState(false);
  const [showSubjectForm, setShowSubjectForm] = useState(false);
  const [officialNameInput, setOfficialNameInput] = useState('');
  const [shortNameInput, setShortNameInput] = useState('');

  // Materials workflow: upload -> preview -> review -> confirm.
  const [selectedSubjectId, setSelectedSubjectId] = useState('');
  const [materials, setMaterials] = useState([]);
  const [materialsLoading, setMaterialsLoading] = useState(false);
  const [uploadingMaterial, setUploadingMaterial] = useState(false);
  const [selectedFile, setSelectedFile] = useState(null);
  const [fileInputKey, setFileInputKey] = useState(0);
  const [currentMaterialId, setCurrentMaterialId] = useState('');
  const [previewingDrafts, setPreviewingDrafts] = useState(false);
  const [confirmingDrafts, setConfirmingDrafts] = useState(false);
  const [drafts, setDrafts] = useState([]);
  const [draftMessage, setDraftMessage] = useState('');
  const [savedLabs, setSavedLabs] = useState([]);
  const [savedLabsLoading, setSavedLabsLoading] = useState(false);
  const [materialText, setMaterialText] = useState('');
  const [loadingMaterialText, setLoadingMaterialText] = useState(false);
  const [showMaterialText, setShowMaterialText] = useState(false);
  const [aiAnalyses, setAiAnalyses] = useState({});
  const [analyzingLabId, setAnalyzingLabId] = useState('');
  const [savingAiAnalysisId, setSavingAiAnalysisId] = useState('');

  const recommendedPlan = planData?.recommended_plan || [];
  const actualOrder = planData?.actual_order || [];
  const progress = planData?.progress || { total_labs: 0, completed_labs: 0, remaining_labs: 0 };
  const completionPercent = progress.total_labs > 0
    ? Math.round((progress.completed_labs / progress.total_labs) * 100)
    : 0;
  const sequenceComparison = useMemo(
    () => buildSequenceComparison(recommendedPlan, actualOrder),
    [recommendedPlan, actualOrder],
  );

  const subjectCount = useMemo(
    () => new Set(recommendedPlan.map((lab) => lab.subject_id)).size,
    [recommendedPlan],
  );

  const refreshPlan = useCallback(async () => {
    if (!studentId.trim() || !semesterId.trim()) {
      setError('Укажите ID студента и семестра в настройках подключения.');
      return;
    }

    setLoading(true);
    setError('');
    setNotice('');
    try {
      const data = await getStudyPlan(studentId.trim(), semesterId.trim());
      setPlanData(data);
      setRemainingInput(data.remaining_lessons === null || data.remaining_lessons === undefined
        ? ''
        : String(data.remaining_lessons));
    } catch (err) {
      setError(err.message || 'Не удалось загрузить учебный план.');
      setPlanData(null);
    } finally {
      setLoading(false);
    }
  }, [studentId, semesterId]);

  useEffect(() => {
    refreshPlan();
  }, [refreshPlan]);

  const refreshSubjects = useCallback(async () => {
    if (!studentId.trim() || !semesterId.trim()) {
      setError('Укажите ID студента и семестра в настройках подключения.');
      return;
    }

    setSubjectsLoading(true);
    setError('');
    try {
      const data = await getSubjects(studentId.trim(), semesterId.trim());
      if (!Array.isArray(data)) {
        throw new Error('Backend вернул неожиданный формат списка дисциплин.');
      }
      setSubjects(data);
      setSelectedSubjectId((current) => (
        data.some((subject) => subject.id === current) ? current : (data[0]?.id || '')
      ));
    } catch (err) {
      setError(err.message || 'Не удалось загрузить список дисциплин.');
    } finally {
      setSubjectsLoading(false);
    }
  }, [studentId, semesterId]);

  useEffect(() => {
    if (activePage === 'subjects' || activePage === 'materials') {
      refreshSubjects();
    }
  }, [activePage, refreshSubjects]);


  const refreshMaterials = useCallback(async () => {
    if (!studentId.trim() || !selectedSubjectId) {
      setMaterials([]);
      return [];
    }

    setMaterialsLoading(true);
    setError('');
    try {
      const response = await getMaterials(studentId.trim(), selectedSubjectId);
      const list = Array.isArray(response)
        ? response
        : (response?.materials || response?.items || response?.results || response?.data || []);
      if (!Array.isArray(list)) {
        throw new Error('Backend вернул неожиданный формат списка материалов.');
      }
      setMaterials(list);
      setCurrentMaterialId((current) => {
        const stillExists = list.some((item) => (item.id || item.material_id || item._id) === current);
        return stillExists ? current : ((list[0]?.id || list[0]?.material_id || list[0]?._id || ''));
      });
      return list;
    } catch (err) {
      setError(err.message || 'Не удалось загрузить список материалов.');
      setMaterials([]);
      return [];
    } finally {
      setMaterialsLoading(false);
    }
  }, [studentId, selectedSubjectId]);

  const refreshSavedLabs = useCallback(async () => {
    if (!studentId.trim() || !selectedSubjectId) {
      setSavedLabs([]);
      return [];
    }
    setSavedLabsLoading(true);
    try {
      const response = await getSavedLabs(studentId.trim(), selectedSubjectId);
      const list = Array.isArray(response) ? response : (response?.labs || response?.items || []);
      const normalizedLabs = Array.isArray(list) ? list : [];
      setSavedLabs(normalizedLabs);

      // Load confirmed analyses from MongoDB so they remain visible after refresh.
      const savedAnalysisResults = await Promise.all(normalizedLabs.map(async (lab) => {
        const labNumber = Number(lab.lab_number);
        const labId = lab.id || lab._id || `${lab.subject_id}-${lab.lab_number}`;
        if (!Number.isInteger(labNumber) || !labId) return null;
        try {
          const saved = await getSavedAiAnalysis(studentId.trim(), selectedSubjectId, labNumber);
          if (!saved || saved.status !== 'confirmed' || !saved.analysis) return null;
          return {
            labId,
            value: {
              status: 'confirmed',
              saved: true,
              analysis: saved.analysis,
              model: saved.model,
              usage: saved.usage,
              confirmed_at: saved.confirmed_at,
              source_material_id: saved.source_material_id,
            },
          };
        } catch {
          // 404 means this lab has not been confirmed yet; keep any current preview.
          return null;
        }
      }));
      const confirmedMap = Object.fromEntries(
        savedAnalysisResults.filter(Boolean).map((item) => [item.labId, item.value]),
      );
      if (Object.keys(confirmedMap).length) {
        setAiAnalyses((current) => ({ ...current, ...confirmedMap }));
      }
      return normalizedLabs;
    } catch (err) {
      setError(err.message || 'Не удалось загрузить сохранённые лабораторные.');
      setSavedLabs([]);
      return [];
    } finally {
      setSavedLabsLoading(false);
    }
  }, [studentId, selectedSubjectId]);

  useEffect(() => {
    if (activePage === 'materials' && selectedSubjectId) {
      refreshMaterials();
      refreshSavedLabs();
    }
  }, [activePage, selectedSubjectId, refreshMaterials, refreshSavedLabs]);

  function getMaterialId(material) {
    return material?.id || material?.material_id || material?._id || '';
  }

  function getMaterialName(material) {
    return material?.file_name || material?.filename || material?.original_filename
      || material?.name || material?.filename_original || 'Методический материал';
  }

  async function handleUploadMaterial(event) {
    event.preventDefault();
    if (!selectedSubjectId) {
      setError('Сначала выберите дисциплину.');
      return;
    }
    if (!selectedFile) {
      setError('Выберите PDF- или DOCX-файл.');
      return;
    }
    const extension = selectedFile.name.split('.').pop()?.toLowerCase();
    if (!['pdf', 'docx'].includes(extension)) {
      setError('Поддерживаются только файлы PDF и DOCX.');
      return;
    }
    if (selectedFile.size > 20 * 1024 * 1024) {
      setError('Размер файла не должен превышать 20 МБ.');
      return;
    }

    setUploadingMaterial(true);
    setError('');
    setNotice('Загружаем документ и извлекаем текст…');
    setDrafts([]);
    setDraftMessage('');
    try {
      const uploaded = await uploadMaterial(studentId.trim(), selectedSubjectId, selectedFile);
      const uploadedId = getMaterialId(uploaded?.material || uploaded?.data || uploaded);
      setSelectedFile(null);
      setFileInputKey((value) => value + 1);
      const refreshed = await refreshMaterials();
      if (uploadedId) {
        setCurrentMaterialId(uploadedId);
      } else if (refreshed.length > 0) {
        const latest = refreshed[refreshed.length - 1];
        setCurrentMaterialId(getMaterialId(latest));
      }
      setNotice(`Документ «${selectedFile.name}» загружен. Теперь можно распознать лабораторные.`);
    } catch (err) {
      setError(err.message || 'Не удалось загрузить материал.');
      setNotice('');
    } finally {
      setUploadingMaterial(false);
    }
  }

  async function handlePreviewDrafts(materialId = currentMaterialId) {
    if (!materialId || !selectedSubjectId) {
      setError('Выберите загруженный материал.');
      return;
    }
    setPreviewingDrafts(true);
    setError('');
    setNotice('');
    setDrafts([]);
    try {
      const response = await previewLabDrafts(studentId.trim(), selectedSubjectId, materialId);
      const found = Array.isArray(response?.labs) ? response.labs : [];
      setDrafts(found.map((lab) => ({
        ...lab,
        selected: true,
        topics: Array.isArray(lab.topics) ? lab.topics : [],
        tools: Array.isArray(lab.tools) ? lab.tools : [],
        source_material: { ...(lab.source_material || {}) },
        goal_source: lab.goal_source ? { ...lab.goal_source } : null,
      })));
      setDraftMessage(response?.message || 'Проверьте распознанные названия, цели и границы источников.');
      if (found.length === 0) {
        setNotice('В документе не удалось автоматически найти лабораторные работы.');
      } else {
        setNotice(`Найдено лабораторных работ: ${found.length}. Проверьте их перед сохранением.`);
      }
    } catch (err) {
      setError(err.message || 'Не удалось распознать лабораторные.');
    } finally {
      setPreviewingDrafts(false);
    }
  }

  function updateDraft(index, patch) {
    setDrafts((current) => current.map((draft, draftIndex) => (
      draftIndex === index ? { ...draft, ...patch } : draft
    )));
  }

  function updateDraftSource(index, field, value) {
    setDrafts((current) => current.map((draft, draftIndex) => (
      draftIndex === index
        ? { ...draft, source_material: { ...(draft.source_material || {}), [field]: value } }
        : draft
    )));
  }

  async function handleConfirmDrafts() {
    if (!currentMaterialId || !selectedSubjectId) {
      setError('Выберите материал, для которого нужно подтвердить лабораторные.');
      return;
    }
    const chosen = drafts.filter((lab) => lab.selected);
    if (chosen.length === 0) {
      setError('Выберите хотя бы одну лабораторную для сохранения.');
      return;
    }

    const numbers = chosen.map((lab) => Number(lab.lab_number));
    if (numbers.some((number) => !Number.isInteger(number) || number < 1) || new Set(numbers).size !== numbers.length) {
      setError('Номера выбранных лабораторных должны быть целыми положительными и не повторяться.');
      return;
    }
    for (const lab of chosen) {
      const source = lab.source_material || {};
      const start = Number(source.start);
      const end = Number(source.end);
      if (!lab.title?.trim() || !Number.isInteger(start) || !Number.isInteger(end) || start < 1 || end < start) {
        setError(`Проверьте название и границы источника лабораторной №${lab.lab_number}.`);
        return;
      }
    }

    const payload = chosen.map((lab) => {
      const item = {
        lab_number: Number(lab.lab_number),
        title: lab.title.trim(),
        goal: (lab.goal || '').trim(),
        topics: Array.isArray(lab.topics) ? lab.topics : [],
        tools: Array.isArray(lab.tools) ? lab.tools : [],
        selected: true,
        source_material: {
          material_id: currentMaterialId,
          location_type: lab.source_material.location_type,
          start: Number(lab.source_material.start),
          end: Number(lab.source_material.end),
        },
      };
      if (lab.goal_source) {
        item.goal_source = {
          material_id: currentMaterialId,
          location_type: lab.goal_source.location_type,
          index: Number(lab.goal_source.index),
        };
      }
      return item;
    });

    setConfirmingDrafts(true);
    setError('');
    setNotice('');
    try {
      const result = await confirmLabDrafts(studentId.trim(), selectedSubjectId, currentMaterialId, payload);
      await refreshSavedLabs();
      setDrafts([]);
      const count = result?.saved_count ?? result?.created_count ?? chosen.length;
      setNotice(`Подтверждение завершено. Сохранено/обновлено работ: ${count}. Для включения новых работ в рекомендованный порядок сформируйте учебный план заново.`);
    } catch (err) {
      setError(err.message || 'Не удалось сохранить подтверждённые лабораторные.');
    } finally {
      setConfirmingDrafts(false);
    }
  }

  async function handleShowMaterialText(materialId = currentMaterialId) {
    if (!materialId || !selectedSubjectId) return;
    setLoadingMaterialText(true);
    setError('');
    try {
      const response = await getMaterialText(studentId.trim(), selectedSubjectId, materialId);
      const textValue = typeof response === 'string'
        ? response
        : (response?.text || response?.extracted_text || response?.content || JSON.stringify(response, null, 2));
      setMaterialText(textValue);
      setShowMaterialText(true);
    } catch (err) {
      setError(err.message || 'Не удалось получить извлечённый текст.');
    } finally {
      setLoadingMaterialText(false);
    }
  }

  async function handleAnalyzeLab(lab) {
    const labId = lab?.id || lab?._id || `${lab?.subject_id}-${lab?.lab_number}`;
    if (!currentMaterialId || !selectedSubjectId) {
      setError('Выберите методический материал, из которого была сохранена лабораторная.');
      return;
    }
    const sourceIds = (lab?.source_materials || []).map((source) => source.material_id);
    if (sourceIds.length > 0 && !sourceIds.includes(currentMaterialId)) {
      setError('Выбранный материал не является источником этой лабораторной. Выберите документ, из которого она была подтверждена.');
      return;
    }

    setAnalyzingLabId(labId);
    setError('');
    setNotice(`ИИ анализирует лабораторную №${lab.lab_number}. Это может занять некоторое время.`);
    try {
      const result = await analyzeLab(
        studentId.trim(),
        selectedSubjectId,
        currentMaterialId,
        lab.lab_number,
      );
      if (!result || !result.analysis) {
        throw new Error('Backend вернул ответ без объекта analysis.');
      }
      setAiAnalyses((current) => ({
        ...current,
        [labId]: { ...result, saved: false, status: 'needs_review' },
      }));
      setNotice(`Предварительный ИИ-анализ лабораторной №${lab.lab_number} готов. Проверьте и отредактируйте результат перед сохранением.`);
    } catch (err) {
      setError(err.message || 'Не удалось выполнить ИИ-анализ лабораторной.');
      setNotice('');
    } finally {
      setAnalyzingLabId('');
    }
  }

  function updateAiAnalysis(labId, patch) {
    setAiAnalyses((current) => ({
      ...current,
      [labId]: {
        ...current[labId],
        analysis: { ...(current[labId]?.analysis || {}), ...patch },
        dirty: true,
      },
    }));
  }

  function updateAiAnalysisList(labId, field, rawValue, parser = (value) => value) {
    const values = String(rawValue).split('\n').map((value) => {
      const trimmed = value.trim();
      return trimmed ? parser(trimmed) : '';
    });
    updateAiAnalysis(labId, { [field]: values });
  }

  function updateAiDependency(labId, index, patch) {
    const current = aiAnalyses[labId]?.analysis?.dependencies || [];
    updateAiAnalysis(labId, {
      dependencies: current.map((dependency, dependencyIndex) => (
        dependencyIndex === index ? { ...dependency, ...patch } : dependency
      )),
    });
  }

  function addAiDependency(labId) {
    const current = aiAnalyses[labId]?.analysis?.dependencies || [];
    updateAiAnalysis(labId, {
      dependencies: [
        ...current,
        {
          lab_number: 1,
          dependency_type: 'uses_artifact',
          reason: '',
          evidence_quote: '',
          evidence_locations: [],
        },
      ],
    });
  }

  function removeAiDependency(labId, index) {
    const current = aiAnalyses[labId]?.analysis?.dependencies || [];
    updateAiAnalysis(labId, {
      dependencies: current.filter((_item, dependencyIndex) => dependencyIndex !== index),
    });
  }

  async function handleConfirmAiAnalysis(lab) {
    const labId = lab?.id || lab?._id || `${lab?.subject_id}-${lab?.lab_number}`;
    const result = aiAnalyses[labId];
    const analysis = result?.analysis;
    if (!analysis) {
      setError('Сначала выполните ИИ-анализ этой лабораторной.');
      return;
    }
    if (!currentMaterialId || !selectedSubjectId) {
      setError('Выберите материал, из которого была получена эта лабораторная.');
      return;
    }
    if (!analysis.recognized_title?.trim() || !analysis.goal?.trim() || !analysis.summary?.trim()) {
      setError('Заполните распознанное название, цель и краткое содержание.');
      return;
    }
    const arrayFields = ['tasks', 'topics', 'tools', 'required_knowledge', 'uncertainties', 'evidence_locations', 'dependencies'];
    for (const field of arrayFields) {
      if (!Array.isArray(analysis[field])) {
        setError(`Поле «${field}» должно быть списком. Проверьте анализ перед сохранением.`);
        return;
      }
    }
    const invalidDependency = analysis.dependencies.find((item) => (
      !Number.isInteger(Number(item.lab_number)) || Number(item.lab_number) < 1
      || !['requires_completion', 'uses_artifact'].includes(item.dependency_type)
      || !String(item.reason || '').trim()
    ));
    if (invalidDependency) {
      setError('Проверьте зависимости: у каждой должны быть корректный номер, тип и объяснение.');
      return;
    }

    const sourceIds = (lab?.source_materials || []).map((source) => source.material_id);
    if (sourceIds.length > 0 && !sourceIds.includes(currentMaterialId)) {
      setError('Выбранный материал не является источником этой лабораторной. Выберите исходную методичку.');
      return;
    }

    const { evidence_locations_text: _evidenceLocationsText, ...analysisForSave } = analysis;

    setSavingAiAnalysisId(labId);
    setError('');
    setNotice('Сохраняем подтверждённый ИИ-анализ в MongoDB…');
    try {
      const saved = await confirmAiAnalysis(
        studentId.trim(),
        selectedSubjectId,
        currentMaterialId,
        Number(lab.lab_number),
        {
          analysis: {
            ...analysisForSave,
            dependencies: analysis.dependencies.map((item) => ({
              lab_number: Number(item.lab_number),
              dependency_type: item.dependency_type,
              reason: String(item.reason || '').trim(),
              evidence_quote: String(item.evidence_quote || '').trim(),
              evidence_locations: (item.evidence_locations || []).map(Number).filter((value) => Number.isInteger(value) && value > 0),
            })),
            tasks: analysis.tasks.map((value) => String(value).trim()).filter(Boolean),
            topics: analysis.topics.map((value) => String(value).trim()).filter(Boolean),
            tools: analysis.tools.map((value) => String(value).trim()).filter(Boolean),
            required_knowledge: analysis.required_knowledge.map((value) => String(value).trim()).filter(Boolean),
            uncertainties: analysis.uncertainties.map((value) => String(value).trim()).filter(Boolean),
            evidence_locations: analysis.evidence_locations.map(Number).filter((value) => Number.isInteger(value) && value > 0),
          },
          model: result.model || 'unknown',
          usage: result.usage || null,
        },
      );
      setAiAnalyses((current) => ({
        ...current,
        [labId]: {
          ...current[labId],
          ...saved,
          saved: true,
          status: 'confirmed',
          analysis: saved.analysis || current[labId].analysis,
        },
      }));
      await refreshSavedLabs();
      setNotice(`ИИ-анализ лабораторной №${lab.lab_number} подтверждён и сохранён в MongoDB.`);
    } catch (err) {
      setError(err.message || 'Не удалось сохранить подтверждённый ИИ-анализ.');
      setNotice('');
    } finally {
      setSavingAiAnalysisId('');
    }
  }

  async function handleGenerate() {
    if (!studentId.trim() || !semesterId.trim()) {
      setError('Укажите ID студента и семестра в настройках подключения.');
      return;
    }
    setGenerating(true);
    setError('');
    setNotice('ИИ формирует рекомендуемую последовательность. Это может занять некоторое время.');
    try {
      await generateStudyPlan(studentId.trim(), semesterId.trim());
      await refreshPlan();
      setNotice('Учебный план успешно сформирован и сохранён.');
    } catch (err) {
      setError(err.message || 'Не удалось сформировать учебный план.');
      setNotice('');
    } finally {
      setGenerating(false);
    }
  }

  async function handleToggleLab(lab) {
    const nextCompleted = !lab.completed;
    setBusyLabId(lab.id);
    setError('');
    setNotice('');
    try {
      await updateLabProgress(studentId.trim(), semesterId.trim(), lab.id, nextCompleted);
      await refreshPlan();
      setNotice(nextCompleted ? 'Лабораторная отмечена выполненной.' : 'Отметка о выполнении снята.');
    } catch (err) {
      setError(err.message || 'Не удалось обновить прогресс.');
    } finally {
      setBusyLabId(null);
    }
  }

  async function handleSaveLessons(event) {
    event.preventDefault();
    const value = Number(remainingInput);
    if (!Number.isInteger(value) || value < 0 || value > 500) {
      setError('Введите целое число от 0 до 500.');
      return;
    }
    setSavingLessons(true);
    setError('');
    setNotice('');
    try {
      await updateRemainingLessons(studentId.trim(), semesterId.trim(), value);
      await refreshPlan();
      setNotice('Количество оставшихся занятий сохранено.');
    } catch (err) {
      setError(err.message || 'Не удалось сохранить количество занятий.');
    } finally {
      setSavingLessons(false);
    }
  }

  function applyConnectionSettings(event) {
    event.preventDefault();
    setShowSettings(false);
    refreshPlan();
  }

  async function handleCreateSubject(event) {
    event.preventDefault();
    const officialName = officialNameInput.trim();
    const shortName = shortNameInput.trim();

    if (!officialName) {
      setError('Введите официальное название дисциплины.');
      return;
    }

    const isDuplicate = subjects.some(
      (subject) => (subject.official_name || '').trim().toLocaleLowerCase('ru-RU')
        === officialName.toLocaleLowerCase('ru-RU'),
    );
    if (isDuplicate) {
      setError('Дисциплина с таким официальным названием уже есть в этом семестре.');
      return;
    }

    const payload = { official_name: officialName };
    if (shortName) payload.short_name = shortName;

    setCreatingSubject(true);
    setError('');
    setNotice('');
    try {
      await createSubject(studentId.trim(), semesterId.trim(), payload);
      setOfficialNameInput('');
      setShortNameInput('');
      setShowSubjectForm(false);
      await refreshSubjects();
      setNotice('Дисциплина успешно создана.');
    } catch (err) {
      setError(err.message || 'Не удалось создать дисциплину.');
    } finally {
      setCreatingSubject(false);
    }
  }

  const isPlanReady = planData?.status === 'ready' && Boolean(planData?.plan);
  const planDocument = planData?.plan || {};
  const planSummary = planDocument.summary || 'После генерации здесь появится объяснение рекомендованного порядка.';
  const relations = Array.isArray(planData?.relations) ? planData.relations : [];
  const relationValidation = planData?.relation_validation || planDocument.relation_validation || null;
  const analysisCoverage = planData?.analysis_coverage || planDocument.analysis_coverage || null;
  const planWarnings = Array.isArray(planDocument.warnings) ? planDocument.warnings : [];

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">L</div>
          <div>
            <div className="brand-name">LabPlanner <span>AI</span></div>
            <div className="brand-caption">Умное планирование обучения</div>
          </div>
        </div>

        <div className="nav-label">РАБОЧЕЕ ПРОСТРАНСТВО</div>
        <button type="button" className={`nav-item ${activePage === 'plan' ? 'active' : ''}`} onClick={() => { setActivePage('plan'); setError(''); setNotice(''); }}>
          <span className="nav-icon">▦</span> Учебный план
        </button>
        <button type="button" className={`nav-item ${activePage === 'materials' ? 'active' : ''}`} onClick={() => { setActivePage('materials'); setError(''); setNotice(''); }}>
          <span className="nav-icon">▤</span> Материалы
        </button>
        <button type="button" className={`nav-item ${activePage === 'subjects' ? 'active' : ''}`} onClick={() => { setActivePage('subjects'); setError(''); setNotice(''); }}>
          <span className="nav-icon">◈</span> Дисциплины
        </button>

        <div className="sidebar-bottom">
          <div className="sidebar-note">
            <div className="note-icon">✦</div>
            <div>
              <strong>Учись в правильном порядке</strong>
              <p>Связывай знания между дисциплинами и отслеживай прогресс.</p>
            </div>
          </div>
          <div className="profile-row">
            <div className="avatar">S</div>
            <div className="profile-info"><strong>Студент</strong><span>Анонимный профиль</span></div>
            <button className="icon-button sidebar-settings" onClick={() => setShowSettings((value) => !value)} aria-label="Настройки">⚙</button>
          </div>
        </div>
      </aside>

      <main className="main-content">
        <header className="topbar">
          <div className="breadcrumbs"><span>Рабочее пространство</span><b>/</b><strong>{activePage === 'plan' ? 'Учебный план' : activePage === 'subjects' ? 'Дисциплины' : 'Материалы'}</strong></div>
          <div className="topbar-right">
            <span className="connection-dot" /> <span className="connection-label">Демо-режим</span>
            <button className="icon-button" onClick={activePage === 'plan' ? refreshPlan : activePage === 'subjects' ? refreshSubjects : refreshMaterials} disabled={activePage === 'plan' ? loading : activePage === 'subjects' ? subjectsLoading : materialsLoading} title="Обновить данные">↻</button>
          </div>
        </header>

        <div className="page-wrap">
          {activePage === 'plan' ? (
            <>
          <section className="page-heading">
            <div>
              <div className="eyebrow">ВАШ УЧЕБНЫЙ ПРОЦЕСС</div>
              <h1>Учебный план</h1>
              <p className="page-subtitle">Рекомендованная последовательность лабораторных и ваш фактический прогресс.</p>
            </div>
            <div className="page-heading-actions">
              {isPlanReady && (
                <button
                  type="button"
                  className="secondary-button print-plan-button"
                  onClick={() => window.print()}
                  title="Открыть печать и при необходимости сохранить план в PDF"
                >
                  Печать / PDF
                </button>
              )}
              <button className="primary-button" onClick={handleGenerate} disabled={generating || loading || !studentId || !semesterId}>
                <span className={generating ? 'spin' : ''}>✦</span>
                {generating ? 'Формируем план…' : 'Сформировать план'}
              </button>
            </div>
          </section>

          {isPlanReady && (
            <section className="print-report-header" aria-hidden="true">
              <h1>LabPlanner AI — учебный план</h1>
              <p>План сформирован: {formatDate(planData?.plan?.generated_at)}</p>
              <p>Выполнено: {progress.completed_labs} из {progress.total_labs} · Прогресс: {completionPercent}% · Осталось занятий: {planData?.remaining_lessons ?? 'не указано'}</p>
            </section>
          )}

          {showSettings && (
            <section className="settings-panel">
              <div className="panel-heading">
                <div><h2>Подключение к данным</h2><p>Используются ID существующего тестового студента и семестра.</p></div>
                <button className="icon-button" onClick={() => setShowSettings(false)} aria-label="Закрыть">×</button>
              </div>
              <form className="settings-form" onSubmit={applyConnectionSettings}>
                <label>Student ID<input value={studentId} onChange={(event) => setStudentId(event.target.value)} placeholder="ID студента" /></label>
                <label>Semester ID<input value={semesterId} onChange={(event) => setSemesterId(event.target.value)} placeholder="ID семестра" /></label>
                <button className="secondary-button" type="submit">Применить и загрузить</button>
              </form>
            </section>
          )}

          {error && <div className="alert alert-error"><span>!</span><div>{error}</div><button onClick={() => setError('')}>×</button></div>}
          {notice && <div className="alert alert-info"><span>✓</span><div>{notice}</div><button onClick={() => setNotice('')}>×</button></div>}

          <section className="stats-grid">
            <div className="stat-card progress-stat">
              <div className="stat-top"><span>Общий прогресс</span><span className="stat-symbol">◔</span></div>
              <div className="stat-main"><strong>{completionPercent}%</strong><span>{progress.completed_labs} из {progress.total_labs} выполнено</span></div>
              <div className="progress-track"><div className="progress-fill" style={{ width: `${completionPercent}%` }} /></div>
            </div>
            <div className="stat-card">
              <div className="stat-top"><span>Осталось лабораторных</span><span className="stat-symbol purple">▤</span></div>
              <div className="stat-main"><strong>{progress.remaining_labs}</strong><span>работ к выполнению</span></div>
              <div className="stat-foot">Всего в плане: {progress.total_labs}</div>
            </div>
            <div className="stat-card">
              <div className="stat-top"><span>Осталось занятий</span><span className="stat-symbol blue">◷</span></div>
              <div className="stat-main"><strong>{planData?.remaining_lessons ?? '—'}</strong><span>занятий в семестре</span></div>
              <div className="stat-foot">Можно изменить ниже</div>
            </div>
            <div className="stat-card">
              <div className="stat-top"><span>Дисциплины</span><span className="stat-symbol green">◇</span></div>
              <div className="stat-main"><strong>{subjectCount}</strong><span>в текущем плане</span></div>
              <div className="stat-foot">По подтверждённым лабораторным</div>
            </div>
          </section>

          {planData?.capacity_warning?.show && (
            <section className="capacity-warning">
              <div className="warning-symbol">!</div>
              <div><strong>Обратите внимание на нагрузку</strong><p>{planData.capacity_warning.message}</p></div>
            </section>
          )}

          <div className="content-grid">
            <section className="panel plan-panel">
              <div className="panel-heading plan-title-row">
                <div>
                  <div className="section-kicker">РЕКОМЕНДАЦИЯ ИИ</div>
                  <h2>Рекомендуемый порядок</h2>
                  <p>{isPlanReady ? `План сформирован ${formatDate(planData.plan.generated_at)}` : 'Здесь появится последовательность лабораторных работ.'}</p>
                </div>
                {isPlanReady && <span className="ai-chip">✦ AI-план</span>}
              </div>

              {loading ? (
                <div className="empty-state"><div className="loader" /><strong>Загружаем учебный план…</strong></div>
              ) : recommendedPlan.length > 0 ? (
                <>
                  <div className="plan-summary"><span className="summary-icon">✦</span><p>{planSummary}</p></div>

                  {(analysisCoverage || relationValidation) && (
                    <section className="plan-quality" aria-label="Проверка обоснования плана">
                      <div className="quality-heading">
                        <strong>На чём основаны рекомендации</strong>
                        <span>Проверка данных</span>
                      </div>
                      <div className="quality-grid">
                        {analysisCoverage && (
                          <div className="quality-metric">
                            <span>Подтверждённые ИИ-анализы</span>
                            <strong>{analysisCoverage.confirmed_analyses ?? 0} из {analysisCoverage.total_labs ?? progress.total_labs}</strong>
                          </div>
                        )}
                        {relationValidation && (
                          <>
                            <div className="quality-metric">
                              <span>Связи прошли проверку</span>
                              <strong>{relationValidation.accepted_count ?? 0}</strong>
                            </div>
                            <div className="quality-metric">
                              <span>Отклонено связей</span>
                              <strong>{relationValidation.rejected_count ?? 0}</strong>
                            </div>
                          </>
                        )}
                      </div>
                      {relationValidation && (relationValidation.candidate_count ?? 0) > 0 && (
                        <p className="quality-note">
                          ИИ предложил связей: {relationValidation.candidate_count}. В план попали только те, для которых backend подтвердил цитаты из обоих анализов.
                        </p>
                      )}
                    </section>
                  )}

                  {planWarnings.length > 0 && (
                    <div className="plan-warnings" role="status">
                      <strong>Замечания к генерации</strong>
                      {planWarnings.map((warning, index) => <p key={`${index}-${warning}`}>{warning}</p>)}
                    </div>
                  )}

                  <div className="lab-list">
                    {recommendedPlan.map((lab, index) => (
                      <article className={`lab-card ${lab.completed ? 'is-completed' : ''}`} key={lab.id}>
                        <div className="lab-index-wrap"><div className={`lab-index ${lab.completed ? 'done' : ''}`}>{lab.completed ? '✓' : index + 1}</div>{index < recommendedPlan.length - 1 && <div className="lab-connector" />}</div>
                        <div className="lab-content">
                          <div className="lab-meta"><span>{lab.subject_name || 'Дисциплина'}</span><span>Лабораторная №{lab.lab_number}</span></div>
                          <h3>{lab.title}</h3>
                          {lab.goal && <p className="lab-goal">{lab.goal}</p>}
                          {Array.isArray(lab.topics) && lab.topics.length > 0 && (
                            <div className="topic-list">{lab.topics.slice(0, 5).map((topic) => <span key={topic}>{topic}</span>)}</div>
                          )}
                          <div className="lab-bottom">
                            {lab.completed
                              ? <span className="completed-label">✓ Выполнено · место в фактическом порядке: {lab.student_position || '—'}</span>
                              : <span className="pending-label">Ожидает выполнения</span>}
                            <button className={`complete-button ${lab.completed ? 'undo' : ''}`} onClick={() => handleToggleLab(lab)} disabled={busyLabId === lab.id}>
                              {busyLabId === lab.id ? 'Сохраняем…' : lab.completed ? 'Снять отметку' : 'Отметить выполненной'}
                            </button>
                          </div>
                        </div>
                      </article>
                    ))}
                  </div>
                </>
              ) : (
                <div className="empty-state">
                  <div className="empty-icon">✦</div>
                  <strong>{planData?.status === 'not_generated' ? 'Учебный план ещё не сформирован' : 'Нет данных для отображения'}</strong>
                  <p>Сформируйте план, чтобы увидеть рекомендованный порядок лабораторных работ.</p>
                  <button className="primary-button small" onClick={handleGenerate} disabled={generating}>{generating ? 'Формируем…' : 'Сформировать план'}</button>
                </div>
              )}
            </section>

            <aside className="right-column">
              <section className="panel lesson-panel">
                <div className="section-kicker">ПЛАНИРОВАНИЕ</div>
                <h2>Оставшиеся занятия</h2>
                <p>Укажите, сколько учебных занятий осталось до конца семестра.</p>
                <form onSubmit={handleSaveLessons} className="lesson-form">
                  <label htmlFor="remaining-lessons">Количество занятий</label>
                  <div className="lesson-input-row">
                    <input id="remaining-lessons" type="number" min="0" max="500" step="1" value={remainingInput} onChange={(event) => setRemainingInput(event.target.value)} placeholder="Например, 12" />
                    <button type="submit" className="save-button" disabled={savingLessons || remainingInput === ''}>{savingLessons ? '…' : 'Сохранить'}</button>
                  </div>
                </form>
                <div className="lesson-help">Система покажет предупреждение, если оставшихся лабораторных больше, чем занятий. Порядок работ при этом не изменяется автоматически.</div>
              </section>

              <section className="panel actual-panel">
                <div className="panel-heading compact-heading"><div><div className="section-kicker">ВАШИ ДЕЙСТВИЯ</div><h2>Фактический порядок</h2></div><span className="count-badge">{actualOrder.length}</span></div>
                {actualOrder.length > 0 ? (
                  <div className="actual-list">
                    {actualOrder.map((lab, index) => (
                      <div className="actual-item" key={lab.id}>
                        <div className="actual-number">{index + 1}</div>
                        <div><strong>{lab.title}</strong><span>{lab.subject_name} · №{lab.lab_number}</span></div>
                        <span className="actual-check">✓</span>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="actual-empty"><span>◷</span><p>Пока нет выполненных лабораторных. Отмечайте работы в рекомендованном списке — они появятся здесь в порядке выполнения.</p></div>
                )}
              </section>

              <section className="panel sequence-panel">
                <div className="panel-heading compact-heading">
                  <div>
                    <div className="section-kicker">АНАЛИЗ ПРОГРЕССА</div>
                    <h2>Сравнение с рекомендацией</h2>
                  </div>
                  <span className="count-badge">{sequenceComparison.items.length}</span>
                </div>
                {sequenceComparison.items.length >= 2 ? (
                  <>
                    <div className={`sequence-status ${sequenceComparison.inversions === 0 ? 'is-match' : 'has-differences'}`}>
                      <strong>
                        {sequenceComparison.inversions === 0
                          ? 'Выполненные работы идут в рекомендованном порядке'
                          : 'Фактический порядок отличается от рекомендации'}
                      </strong>
                      <span>
                        {sequenceComparison.inversions === 0
                          ? 'Среди отмеченных работ отклонений по очередности нет.'
                          : `Обнаружено обратных пар: ${sequenceComparison.inversions}. Это не отменяет выполнение работ.`}
                      </span>
                    </div>
                    <div className="sequence-metrics">
                      <div className="sequence-metric">
                        <strong>{sequenceComparison.alignedPairs}/{sequenceComparison.totalPairs}</strong>
                        <span>пар сохранили рекомендованный порядок</span>
                      </div>
                      <div className="sequence-metric">
                        <strong>{sequenceComparison.inversions}</strong>
                        <span>пар выполнено в обратном порядке</span>
                      </div>
                    </div>
                    <div className="sequence-rows">
                      {sequenceComparison.items.map((item) => (
                        <div
                          className={`sequence-row ${item.actualPosition === item.recommendedPosition ? 'is-aligned' : 'is-shifted'}`}
                          key={item.lab.id}
                        >
                          <span className="sequence-actual-position">Факт №{item.actualPosition}</span>
                          <div className="sequence-lab-info">
                            <strong>{item.lab.title}</strong>
                            <span>{item.lab.subject_name || 'Дисциплина'} · лабораторная №{item.lab.lab_number}</span>
                          </div>
                          <span className="sequence-recommended-position">ИИ №{item.recommendedPosition}</span>
                        </div>
                      ))}
                    </div>
                    <p className="sequence-note">Сравнивается относительная очередность только уже выполненных лабораторных. Невыполненные работы не учитываются.</p>
                  </>
                ) : (
                  <div className="actual-empty">
                    <span>↕</span>
                    <p>Отметьте выполненными хотя бы две лабораторные, чтобы сравнить фактическую очередность с рекомендованной.</p>
                  </div>
                )}
              </section>

              <section className="panel relations-panel">
                <div className="panel-heading compact-heading"><div><div className="section-kicker">СВЯЗИ МЕЖДУ ЗНАНИЯМИ</div><h2>Почему такой порядок?</h2></div></div>
                {relations.length > 0 ? (
                  <div className="relations-list">
                    {relations.map((relation, index) => {
                      const from = recommendedPlan.find((lab) => lab.id === relation.from_lab_id);
                      const to = recommendedPlan.find((lab) => lab.id === relation.to_lab_id);
                      const hasEvidence = Boolean(relation.source_evidence || relation.target_evidence);
                      const evidenceWasChecked = relation.evidence_validation === 'confirmed_analysis_quotes';
                      return (
                        <div className="relation-item" key={`${relation.from_lab_id}-${relation.to_lab_id}-${index}`}>
                          <div className="relation-kind">
                            <span>Рекомендательная связь</span>
                            {evidenceWasChecked && <span className="relation-verified">✓ Проверено</span>}
                          </div>
                          <strong>{from?.title || 'Предыдущая работа'}</strong>
                          <span className="relation-arrow">↓</span>
                          <strong>{to?.title || 'Следующая работа'}</strong>
                          <p className="relation-reason">{relation.reason}</p>
                          {hasEvidence ? (
                            <div className="relation-evidence">
                              {relation.source_evidence && (
                                <div className="evidence-quote">
                                  <span>В первой работе указано</span>
                                  <blockquote>«{relation.source_evidence}»</blockquote>
                                </div>
                              )}
                              {relation.target_evidence && (
                                <div className="evidence-quote">
                                  <span>Во второй работе указано</span>
                                  <blockquote>«{relation.target_evidence}»</blockquote>
                                </div>
                              )}
                            </div>
                          ) : (
                            <div className="relation-no-evidence">Для этой ранее сохранённой связи цитаты-основания недоступны.</div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                ) : (
                  <div className="actual-empty"><span>✧</span><p>После анализа нескольких дисциплин здесь появятся объяснения полезных связей между лабораторными.</p></div>
                )}
              </section>
            </aside>
          </div>

          <footer className="page-footer">
            <span>LabPlanner AI · Демонстрационная версия</span>
            <span>Backend: <code>127.0.0.1:8001</code> · Student: <code>{shortId(studentId)}</code> · Semester: <code>{shortId(semesterId)}</code></span>
            <button onClick={() => setShowSettings((value) => !value)}>Настройки подключения</button>
          </footer>
            </>
          ) : activePage === 'subjects' ? (
            <>
              <section className="page-heading">
                <div>
                  <div className="eyebrow">СТРУКТУРА СЕМЕСТРА</div>
                  <h1>Дисциплины</h1>
                  <p className="page-subtitle">Управляйте предметами, по которым вы загружаете методические материалы.</p>
                </div>
                <button className="primary-button" onClick={() => setShowSubjectForm((value) => !value)}>
                  <span>＋</span>{showSubjectForm ? 'Закрыть форму' : 'Добавить дисциплину'}
                </button>
              </section>

              <section className="subjects-overview">
                <div className="subjects-overview-icon">◈</div>
                <div>
                  <strong>{subjects.length} {subjects.length === 1 ? 'дисциплина' : subjects.length >= 2 && subjects.length <= 4 ? 'дисциплины' : 'дисциплин'} в семестре</strong>
                  <p>Официальное название хранится в базе, короткое название используется для удобного отображения.</p>
                </div>
                <button className="secondary-button" onClick={refreshSubjects} disabled={subjectsLoading}>{subjectsLoading ? 'Обновляем…' : 'Обновить список'}</button>
              </section>

              {showSubjectForm && (
                <section className="panel subject-form-panel">
                  <div className="panel-heading">
                    <div><div className="section-kicker">НОВАЯ ЗАПИСЬ</div><h2>Добавить дисциплину</h2><p>Укажите название так, как оно записано в учебном плане.</p></div>
                    <button className="icon-button" onClick={() => setShowSubjectForm(false)} aria-label="Закрыть форму">×</button>
                  </div>
                  <form className="subject-form" onSubmit={handleCreateSubject}>
                    <label>
                      Официальное название <span className="required-mark">*</span>
                      <input value={officialNameInput} onChange={(event) => setOfficialNameInput(event.target.value)} maxLength={200} required placeholder="Например, Базы данных" />
                    </label>
                    <label>
                      Короткое название <span className="optional-mark">необязательно</span>
                      <input value={shortNameInput} onChange={(event) => setShortNameInput(event.target.value)} maxLength={80} placeholder="Например, БД" />
                    </label>
                    <div className="subject-form-actions">
                      <button className="secondary-button" type="button" onClick={() => { setShowSubjectForm(false); setOfficialNameInput(''); setShortNameInput(''); }}>Отмена</button>
                      <button className="primary-button" type="submit" disabled={creatingSubject || !officialNameInput.trim()}>{creatingSubject ? 'Создаём…' : 'Создать дисциплину'}</button>
                    </div>
                  </form>
                </section>
              )}

              <section className="subjects-list-section">
                <div className="section-heading-row">
                  <div><div className="section-kicker">ТЕКУЩИЙ СЕМЕСТР</div><h2>Ваши дисциплины</h2></div>
                  <span className="count-badge">{subjects.length}</span>
                </div>

                {subjectsLoading && subjects.length === 0 ? (
                  <div className="panel empty-state"><div className="loader" /><strong>Загружаем дисциплины…</strong></div>
                ) : subjects.length > 0 ? (
                  <div className="subjects-grid">
                    {subjects.map((subject) => (
                      <article className="panel subject-card" key={subject.id}>
                        <div className="subject-card-top">
                          <div className="subject-mark">{(subject.short_name || subject.official_name || 'Д').trim().charAt(0).toLocaleUpperCase('ru-RU')}</div>
                          <span className="subject-status"><span /> В семестре</span>
                        </div>
                        <div className="section-kicker">ДИСЦИПЛИНА</div>
                        <h3>{subject.official_name}</h3>
                        <div className="subject-short-row">
                          <span>Короткое название</span>
                          <strong>{subject.short_name || 'Не задано'}</strong>
                        </div>
                        <div className="subject-card-footer">
                          <span>ID: <code>{shortId(subject.id)}</code></span>
                          <span>Добавлена {formatDate(subject.created_at)}</span>
                        </div>
                      </article>
                    ))}
                  </div>
                ) : (
                  <div className="panel empty-state subjects-empty">
                    <div className="empty-icon">◈</div>
                    <strong>Пока нет дисциплин</strong>
                    <p>Добавьте первую дисциплину, чтобы затем загрузить методические материалы и распознать лабораторные работы.</p>
                    <button className="primary-button small" onClick={() => setShowSubjectForm(true)}>Добавить дисциплину</button>
                  </div>
                )}
              </section>

              <footer className="page-footer">
                <span>LabPlanner AI · Дисциплины семестра</span>
                <span>Student: <code>{shortId(studentId)}</code> · Semester: <code>{shortId(semesterId)}</code></span>
                <button onClick={() => setShowSettings((value) => !value)}>Настройки подключения</button>
              </footer>
            </>
          ) : (
            <>
              <section className="page-heading">
                <div>
                  <div className="eyebrow">БИБЛИОТЕКА ДОКУМЕНТОВ</div>
                  <h1>Материалы</h1>
                  <p className="page-subtitle">Загрузите методичку, проверьте найденные лабораторные и сохраните подтверждённые работы.</p>
                </div>
                <button className="secondary-button" onClick={() => { refreshMaterials(); refreshSavedLabs(); }} disabled={materialsLoading || savedLabsLoading}>
                  {(materialsLoading || savedLabsLoading) ? 'Обновляем…' : 'Обновить данные'}
                </button>
              </section>

              {error && <div className="alert alert-error"><span>!</span><div>{error}</div><button onClick={() => setError('')}>×</button></div>}
              {notice && <div className="alert alert-info"><span>✓</span><div>{notice}</div><button onClick={() => setNotice('')}>×</button></div>}

              <section className="panel material-upload-panel">
                <div className="panel-heading">
                  <div><div className="section-kicker">ШАГ 1 · ЗАГРУЗКА</div><h2>Добавить методический материал</h2><p>Выберите дисциплину и файл PDF или DOCX до 20 МБ.</p></div>
                  <span className="ai-chip">PDF / DOCX</span>
                </div>
                <form className="material-upload-form" onSubmit={handleUploadMaterial}>
                  <label>
                    Дисциплина
                    <select value={selectedSubjectId} onChange={(event) => { setSelectedSubjectId(event.target.value); setDrafts([]); setCurrentMaterialId(''); setMaterialText(''); }} required>
                      <option value="">Выберите дисциплину</option>
                      {subjects.map((subject) => <option key={subject.id} value={subject.id}>{subject.official_name}{subject.short_name ? ` (${subject.short_name})` : ''}</option>)}
                    </select>
                  </label>
                  <label className="file-picker-label">
                    Файл методички
                    <input key={fileInputKey} type="file" accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document" onChange={(event) => setSelectedFile(event.target.files?.[0] || null)} />
                    <span className="file-picker-hint">{selectedFile ? selectedFile.name : 'Выберите PDF или DOCX на компьютере'}</span>
                  </label>
                  <button className="primary-button" type="submit" disabled={uploadingMaterial || !selectedFile || !selectedSubjectId}>
                    {uploadingMaterial ? 'Загружаем и обрабатываем…' : 'Загрузить материал'}
                  </button>
                </form>
                <div className="lesson-help">Файл и извлечённый текст сохраняются на сервере. После успешной загрузки можно запустить предварительное распознавание.</div>
              </section>

              <div className="materials-layout">
                <section className="panel materials-list-panel">
                  <div className="panel-heading compact-heading">
                    <div><div className="section-kicker">ШАГ 2 · ВЫБОР ДОКУМЕНТА</div><h2>Загруженные материалы</h2><p>Выберите документ, для которого нужно найти лабораторные.</p></div>
                    <span className="count-badge">{materials.length}</span>
                  </div>
                  {subjectsLoading ? (
                    <div className="empty-state"><div className="loader" /><strong>Загружаем дисциплины…</strong></div>
                  ) : !selectedSubjectId ? (
                    <div className="actual-empty"><span>◈</span><p>Сначала создайте дисциплину в разделе «Дисциплины».</p></div>
                  ) : materialsLoading && materials.length === 0 ? (
                    <div className="empty-state"><div className="loader" /><strong>Загружаем материалы…</strong></div>
                  ) : materials.length > 0 ? (
                    <div className="materials-list">
                      {materials.map((material, index) => {
                        const materialId = getMaterialId(material);
                        const status = material.extraction_status || material.processing_status || material.status || 'uploaded';
                        const isCurrent = materialId === currentMaterialId;
                        return (
                          <button type="button" className={`material-row ${isCurrent ? 'selected' : ''}`} key={materialId || index} onClick={() => { setCurrentMaterialId(materialId); setDrafts([]); setDraftMessage(''); setShowMaterialText(false); }}>
                            <span className="material-file-icon">{(material.file_type || getMaterialName(material).split('.').pop() || '').toLowerCase().includes('pdf') ? 'PDF' : 'DOC'}</span>
                            <span className="material-row-main"><strong>{getMaterialName(material)}</strong><small>{material.page_count ? `${material.page_count} стр.` : ''}{material.character_count ? ` · ${Number(material.character_count).toLocaleString('ru-RU')} символов` : ''}</small></span>
                            <span className={`material-status ${status === 'completed' ? 'ready' : ''}`}>{status === 'completed' ? 'Обработан' : status}</span>
                          </button>
                        );
                      })}
                    </div>
                  ) : (
                    <div className="empty-state material-empty"><div className="empty-icon">▤</div><strong>Материалов пока нет</strong><p>Загрузите методичку для выбранной дисциплины — она появится здесь.</p></div>
                  )}
                  {currentMaterialId && (
                    <div className="material-actions">
                      <button className="secondary-button" type="button" onClick={() => handleShowMaterialText()} disabled={loadingMaterialText}>{loadingMaterialText ? 'Загружаем текст…' : 'Просмотреть извлечённый текст'}</button>
                      <button className="primary-button" type="button" onClick={() => handlePreviewDrafts()} disabled={previewingDrafts}>{previewingDrafts ? 'Распознаём…' : 'Найти лабораторные'}</button>
                    </div>
                  )}
                  {showMaterialText && (
                    <div className="material-text-panel">
                      <div className="panel-heading compact-heading"><h3>Извлечённый текст</h3><button className="icon-button" onClick={() => setShowMaterialText(false)} aria-label="Закрыть текст">×</button></div>
                      <pre>{materialText}</pre>
                    </div>
                  )}
                </section>

                <section className="panel saved-labs-panel">
                  <div className="panel-heading compact-heading">
                    <div><div className="section-kicker">СОХРАНЁННЫЕ РАБОТЫ</div><h2>Лабораторные работы</h2><p>Уже подтверждённые работы в выбранной дисциплине.</p></div>
                    <span className="count-badge">{savedLabs.length}</span>
                  </div>
                  {savedLabsLoading ? (
                    <div className="empty-state"><div className="loader" /><strong>Загружаем работы…</strong></div>
                  ) : savedLabs.length > 0 ? (
                    <div className="saved-labs-list">
                      {savedLabs.map((lab, index) => {
                        const labId = lab.id || lab._id || `${lab.subject_id}-${lab.lab_number}`;
                        const analysisResult = aiAnalyses[labId];
                        const analysis = analysisResult?.analysis;
                        return (
                          <article className="saved-lab-analysis-card" key={labId || `${lab.lab_number}-${index}`}>
                            <div className="saved-lab-row">
                              <span>№{lab.lab_number}</span>
                              <div className="saved-lab-main">
                                <strong>{lab.title}</strong>
                                <small>{lab.review_status || 'confirmed'}{lab.source_materials?.length ? ` · источников: ${lab.source_materials.length}` : ''}</small>
                              </div>
                              <button
                                className="secondary-button ai-analysis-button"
                                type="button"
                                onClick={() => handleAnalyzeLab(lab)}
                                disabled={Boolean(analyzingLabId)}
                              >
                                {analyzingLabId === labId ? 'Анализируем…' : analysis ? 'Повторить анализ' : 'ИИ-анализ'}
                              </button>
                            </div>
                            {analysis && (
                              <details className="ai-analysis-result" open>
                                <summary>
                                  <span>Результат ИИ-анализа</span>
                                  <small>{analysisResult.model || 'AI'} · {analysisResult.saved ? 'подтверждён и сохранён' : 'предварительный просмотр'}</small>
                                </summary>
                                <div className="ai-analysis-body">
                                  <div className={analysisResult.saved ? 'analysis-saved-note' : 'analysis-save-warning'}>
                                    {analysisResult.saved
                                      ? `Подтверждённый анализ сохранён в MongoDB${analysisResult.confirmed_at ? ` · ${formatDate(analysisResult.confirmed_at)}` : ''}. Его можно отредактировать и сохранить повторно.`
                                      : 'Это предварительный результат. Проверьте поля, исправьте неточности и подтвердите анализ для сохранения в MongoDB.'}
                                  </div>
                                  <label className="analysis-editor-field"><span>Распознанное название</span><textarea rows="2" value={analysis.recognized_title || ''} onChange={(event) => updateAiAnalysis(labId, { recognized_title: event.target.value })} /></label>
                                  <label className="analysis-editor-field"><span>Цель</span><textarea rows="3" value={analysis.goal || ''} onChange={(event) => updateAiAnalysis(labId, { goal: event.target.value })} /></label>
                                  <label className="analysis-editor-field"><span>Краткое содержание</span><textarea rows="4" value={analysis.summary || ''} onChange={(event) => updateAiAnalysis(labId, { summary: event.target.value })} /></label>
                                  <div className="analysis-editor-grid">
                                    <label className="analysis-editor-field"><span>Практические задания · по одному на строку</span><textarea rows={Math.min(12, Math.max(4, analysis.tasks?.length || 4))} value={(analysis.tasks || []).join('\n')} onChange={(event) => updateAiAnalysisList(labId, 'tasks', event.target.value)} /></label>
                                    <label className="analysis-editor-field"><span>Темы · по одной на строку</span><textarea rows="5" value={(analysis.topics || []).join('\n')} onChange={(event) => updateAiAnalysisList(labId, 'topics', event.target.value)} /></label>
                                    <label className="analysis-editor-field"><span>Инструменты · по одному на строку</span><textarea rows="5" value={(analysis.tools || []).join('\n')} onChange={(event) => updateAiAnalysisList(labId, 'tools', event.target.value)} /></label>
                                    <label className="analysis-editor-field"><span>Необходимые знания · по одному на строку</span><textarea rows="5" value={(analysis.required_knowledge || []).join('\n')} onChange={(event) => updateAiAnalysisList(labId, 'required_knowledge', event.target.value)} /></label>
                                  </div>
                                  <div className="analysis-dependencies-editor">
                                    <div className="analysis-editor-section-heading"><strong>Зависимости от других лабораторных</strong><button type="button" className="secondary-button" onClick={() => addAiDependency(labId)}>Добавить связь</button></div>
                                    {(analysis.dependencies || []).length ? analysis.dependencies.map((dependency, dependencyIndex) => (
                                      <div className="analysis-dependency-row" key={`${labId}-dep-${dependencyIndex}`}>
                                        <div className="analysis-dependency-controls">
                                          <label>№ лабораторной<input type="number" min="1" value={dependency.lab_number ?? ''} onChange={(event) => updateAiDependency(labId, dependencyIndex, { lab_number: Number(event.target.value) })} /></label>
                                          <label>Тип связи<select value={dependency.dependency_type || 'uses_artifact'} onChange={(event) => updateAiDependency(labId, dependencyIndex, { dependency_type: event.target.value })}><option value="uses_artifact">Использует результат</option><option value="requires_completion">Требует выполнения</option></select></label>
                                          <button type="button" className="text-danger-button" onClick={() => removeAiDependency(labId, dependencyIndex)}>Удалить</button>
                                        </div>
                                        <label className="analysis-editor-field"><span>Объяснение связи</span><textarea rows="2" value={dependency.reason || ''} onChange={(event) => updateAiDependency(labId, dependencyIndex, { reason: event.target.value })} /></label>
                                        <label className="analysis-editor-field"><span>Цитата из методички</span><textarea rows="2" value={dependency.evidence_quote || ''} onChange={(event) => updateAiDependency(labId, dependencyIndex, { evidence_quote: event.target.value })} /></label>
                                        <label className="analysis-editor-field"><span>Страницы / блоки подтверждения · номера через запятую</span><input value={dependency.evidence_locations_text ?? (dependency.evidence_locations || []).join(', ')} onChange={(event) => updateAiDependency(labId, dependencyIndex, { evidence_locations_text: event.target.value, evidence_locations: event.target.value.split(',').map((value) => Number(value.trim())).filter((value) => Number.isInteger(value) && value > 0) })} /></label>
                                      </div>
                                    )) : <p className="analysis-empty">Явные зависимости не обнаружены. Добавляйте связь только при наличии подтверждения в методичке.</p>}
                                  </div>
                                  <div className="analysis-editor-grid">
                                    <label className="analysis-editor-field"><span>Страницы / блоки источника · по одному номеру на строку</span><textarea rows="3" value={analysis.evidence_locations_text ?? (analysis.evidence_locations || []).join('\n')} onChange={(event) => updateAiAnalysis(labId, { evidence_locations_text: event.target.value, evidence_locations: event.target.value.split('\n').map((value) => Number(value.trim())).filter((value) => Number.isInteger(value) && value > 0) })} /></label>
                                    <label className="analysis-editor-field"><span>Что требует ручной проверки · по одному пункту на строку</span><textarea rows="4" value={(analysis.uncertainties || []).join('\n')} onChange={(event) => updateAiAnalysisList(labId, 'uncertainties', event.target.value)} /></label>
                                  </div>
                                  <div className="analysis-editor-actions">
                                    <span className="analysis-footer">Токены модели: {analysisResult.usage?.total_tokens ?? '—'} · Все поля можно исправить перед подтверждением.</span>
                                    <button className="primary-button" type="button" onClick={() => handleConfirmAiAnalysis(lab)} disabled={savingAiAnalysisId === labId || analyzingLabId === labId}>
                                      {savingAiAnalysisId === labId ? 'Сохраняем…' : analysisResult.saved ? 'Сохранить изменения' : 'Подтвердить и сохранить анализ'}
                                    </button>
                                  </div>
                                </div>
                              </details>
                            )}
                          </article>
                        );
                      })}
                    </div>
                  ) : (
                    <div className="actual-empty"><span>✓</span><p>Сохранённых лабораторных работ пока нет.</p></div>
                  )}
                </section>
              </div>

              {drafts.length > 0 && (
                <section className="panel draft-review-panel">
                  <div className="panel-heading">
                    <div><div className="section-kicker">ШАГ 3 · ПРОВЕРКА И ПОДТВЕРЖДЕНИЕ</div><h2>Распознанные лабораторные</h2><p>{draftMessage}</p></div>
                    <span className="count-badge">{drafts.filter((lab) => lab.selected).length} / {drafts.length}</span>
                  </div>
                  <div className="draft-review-note"><strong>Важно:</strong> это предварительное распознавание по структуре документа. Проверьте названия, цели и диапазоны страниц. В MongoDB будут сохранены только отмеченные работы.</div>
                  <div className="draft-list">
                    {drafts.map((lab, index) => (
                      <article className={`draft-card ${lab.selected ? 'included' : 'excluded'}`} key={`${lab.lab_number}-${index}`}>
                        <div className="draft-card-top">
                          <label className="draft-checkbox"><input type="checkbox" checked={Boolean(lab.selected)} onChange={(event) => updateDraft(index, { selected: event.target.checked })} /><span>Включить в сохранение</span></label>
                          <span className="draft-number">Лабораторная №{lab.lab_number}</span>
                        </div>
                        <div className="draft-fields">
                          <label>Номер<input type="number" min="1" max="100" value={lab.lab_number} onChange={(event) => updateDraft(index, { lab_number: event.target.value })} /></label>
                          <label className="draft-title-field">Название<input value={lab.title || ''} maxLength={500} onChange={(event) => updateDraft(index, { title: event.target.value })} /></label>
                          <label className="draft-goal-field">Цель<textarea rows="3" value={lab.goal || ''} maxLength={10000} onChange={(event) => updateDraft(index, { goal: event.target.value })} /></label>
                          <label>Начало источника<input type="number" min="1" value={lab.source_material?.start ?? ''} onChange={(event) => updateDraftSource(index, 'start', event.target.value)} /></label>
                          <label>Конец источника<input type="number" min="1" value={lab.source_material?.end ?? ''} onChange={(event) => updateDraftSource(index, 'end', event.target.value)} /></label>
                          <div className="draft-location">Тип источника: <strong>{lab.source_material?.location_type === 'page' ? 'страницы PDF' : 'блоки DOCX'}</strong></div>
                        </div>
                      </article>
                    ))}
                  </div>
                  <div className="draft-actions">
                    <button className="secondary-button" type="button" onClick={() => setDrafts([])} disabled={confirmingDrafts}>Отменить проверку</button>
                    <button className="primary-button" type="button" onClick={handleConfirmDrafts} disabled={confirmingDrafts || drafts.every((lab) => !lab.selected)}>{confirmingDrafts ? 'Сохраняем…' : `Подтвердить выбранные (${drafts.filter((lab) => lab.selected).length})`}</button>
                  </div>
                </section>
              )}

              <footer className="page-footer">
                <span>LabPlanner AI · Материалы и лабораторные работы</span>
                <span>Student: <code>{shortId(studentId)}</code> · Subject: <code>{shortId(selectedSubjectId)}</code></span>
                <button onClick={() => setShowSettings((value) => !value)}>Настройки подключения</button>
              </footer>
            </>
          )}
        </div>
      </main>
    </div>
  );
}

export default App;
