import * as XLSX from 'xlsx';

/**
 * Excel templates definitions for Coordinators, Students, and Conferences
 */
export const TEMPLATES = {
  coordinators: {
    columns: ['Coordinator Name', 'Email ID', 'Assigned Sections', 'Initial Password'],
    sampleData: [
      {
        'Coordinator Name': 'Dr. Sarah Jenkins',
        'Email ID': 'sarah.jenkins@college.edu',
        'Assigned Sections': 'CSE-A, CSE-B',
        'Initial Password': 'CoordPass@2026'
      },
      {
        'Coordinator Name': 'Prof. Rajesh Kumar',
        'Email ID': 'rajesh.kumar@college.edu',
        'Assigned Sections': 'ECE-A',
        'Initial Password': 'CoordPass@2026'
      }
    ],
    filename: 'coordinators_import_template.xlsx'
  },
  students: {
    columns: ['Roll Number', 'Student Name', 'Email ID', 'Phone Number', 'Academic Year', 'Section', 'Initial Password'],
    sampleData: [
      {
        'Roll Number': '23C524',
        'Student Name': 'Bala Rajashekar',
        'Email ID': '23c524@college.edu',
        'Phone Number': '9876543210',
        'Academic Year': '2025-2026',
        'Section': 'CSE-A',
        'Initial Password': 'StudentPass@2026'
      },
      {
        'Roll Number': '23C525',
        'Student Name': 'Ananya Sharma',
        'Email ID': '23c525@college.edu',
        'Phone Number': '9876543211',
        'Academic Year': '2025-2026',
        'Section': 'CSE-A',
        'Initial Password': 'StudentPass@2026'
      }
    ],
    filename: 'students_import_template.xlsx'
  },
  conferences: {
    columns: ['Conference Full Name', 'Conference Short Name', 'Application Link', 'Deadline'],
    sampleData: [
      {
        'Conference Full Name': 'International Conference on Machine Learning and Data Engineering',
        'Conference Short Name': 'ICMLDE 2026',
        'Application Link': 'https://cmt3.research.microsoft.com/ICMLDE2026',
        'Deadline': '2026-11-15T23:59:00'
      },
      {
        'Conference Full Name': 'IEEE International Conference on Advanced Computing & Communications',
        'Conference Short Name': 'ADCOM 2026',
        'Application Link': 'https://cmt3.research.microsoft.com/ADCOM2026',
        'Deadline': '2026-11-20T18:00:00'
      }
    ],
    filename: 'conferences_import_template.xlsx'
  },
  teamMapping: {
    columns: ['S.No', 'Team no', 'RollNumber'],
    sampleTeams: [
      { serialNumber: '1', teamName: 'C5B1', rollNumbers: ['24471A05FM', '244171A05FA'] },
      { serialNumber: '2', teamName: 'C5B2', rollNumbers: ['24471A05J8', '24471A05K8'] },
    ],
    filename: 'team_mapping_template.xlsx'
  }
};

/**
 * Builds the exact merged-cell team mapping workbook matching:
 * Columns: S.No | Team no | RollNumber
 * where S.No and Team no are vertically merged across 3 sub-rows per team
 * (2 sample roll numbers + 1 blank sub-row).
 */
export const buildTeamMappingTemplateWorkbook = () => {
  const sampleTeams = TEMPLATES.teamMapping.sampleTeams;
  const rows = [TEMPLATES.teamMapping.columns];
  const merges = [];

  sampleTeams.forEach((team) => {
    const startRow = rows.length; // 1-indexed after header
    const slotCount = Math.max(team.rollNumbers.length + 1, 3);
    for (let i = 0; i < slotCount; i += 1) {
      rows.push([
        i === 0 ? team.serialNumber : '',
        i === 0 ? team.teamName : '',
        team.rollNumbers[i] || '',
      ]);
    }
    const endRow = startRow + slotCount - 1;
    if (endRow > startRow) {
      merges.push({ s: { r: startRow, c: 0 }, e: { r: endRow, c: 0 } });
      merges.push({ s: { r: startRow, c: 1 }, e: { r: endRow, c: 1 } });
    }
  });

  const ws = XLSX.utils.aoa_to_sheet(rows);
  ws['!merges'] = merges;
  ws['!cols'] = [{ wch: 10 }, { wch: 16 }, { wch: 22 }];

  // Preserve leading zeros as text across all data cells
  for (let r = 1; r < rows.length; r += 1) {
    for (let c = 0; c < 3; c += 1) {
      const addr = XLSX.utils.encode_cell({ r, c });
      if (ws[addr] && ws[addr].v !== '') {
        ws[addr].t = 's';
        ws[addr].z = '@';
      }
    }
  }

  const wb = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(wb, ws, 'Teams');
  return wb;
};

/**
 * Downloads a pre-formatted Excel template with instructions and samples.
 */
export const downloadTemplate = (type) => {
  const template = TEMPLATES[type];
  if (!template) throw new Error(`Unknown template type: ${type}`);

  if (type === 'teamMapping') {
    const wb = buildTeamMappingTemplateWorkbook();
    XLSX.writeFile(wb, template.filename);
    return;
  }

  const ws = XLSX.utils.json_to_sheet(template.sampleData, { header: template.columns });
  const wb = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(wb, ws, 'Template');
  XLSX.writeFile(wb, template.filename);
};

/**
 * Parses an uploaded Excel or CSV file into an array of objects.
 */
export const parseExcelFile = (file) => {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();

    reader.onload = (e) => {
      try {
        const data = new Uint8Array(e.target.result);
        const workbook = XLSX.read(data, { type: 'array' });
        const sheetName = workbook.SheetNames[0];
        const sheet = workbook.Sheets[sheetName];
        const jsonData = XLSX.utils.sheet_to_json(sheet, { defval: '' });
        resolve(jsonData);
      } catch (err) {
        reject(new Error('Failed to parse file. Please upload a valid .xlsx, .xls or .csv file.'));
      }
    };

    reader.onerror = () => reject(new Error('Error reading file.'));
    reader.readAsArrayBuffer(file);
  });
};

/**
 * Case-insensitive & whitespace-tolerant Excel column lookup helper.
 */
const getCellValue = (row, aliases) => {
  if (!row || typeof row !== 'object') return '';
  // Build normalized key map once per row
  const normRow = {};
  Object.keys(row).forEach((k) => {
    normRow[String(k).trim().toLowerCase().replace(/[\s_]+/g, '')] = row[k];
  });
  for (const alias of aliases) {
    const key = alias.trim().toLowerCase().replace(/[\s_]+/g, '');
    if (normRow[key] !== undefined && normRow[key] !== null && String(normRow[key]).trim() !== '') {
      return String(normRow[key]).trim();
    }
  }
  return '';
};

/**
 * Validates rows against requirements and produces row-level error reports.
 */
export const validateImportRows = (rows, type) => {
  const errors = [];
  const validRows = [];

  rows.forEach((row, idx) => {
    const rowNum = idx + 2; // +2 for 1-indexed and header row
    const rowErrors = [];

    if (type === 'coordinators') {
      const name = getCellValue(row, ['Coordinator Name', 'Name', 'Full Name', 'Faculty Name']);
      const email = getCellValue(row, ['Email ID', 'Email', 'Mail', 'Official Email']);
      const sections = getCellValue(row, ['Assigned Sections', 'Sections', 'Section']);
      const password = getCellValue(row, ['Initial Password', 'Password']);

      if (!name) rowErrors.push('Coordinator Name is required');
      if (!email || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) rowErrors.push('Valid Email ID is required');
      if (!sections) rowErrors.push('Assigned Sections is required (e.g. CSE-A, CSE-B)');
      if (!password || password.length < 6) rowErrors.push('Initial Password is required (min 6 characters)');

      if (rowErrors.length > 0) {
        errors.push({ rowNumber: rowNum, errors: rowErrors, raw: row });
      } else {
        validRows.push({
          name,
          email,
          assignedSections: sections.split(',').map((s) => s.trim()).filter(Boolean),
          initialPassword: password
        });
      }
    } else if (type === 'students') {
      const rollNumber = getCellValue(row, ['Roll Number', 'Roll No', 'RollNo', 'Hall Ticket', 'ID']);
      const studentName = getCellValue(row, ['Student Name', 'Name', 'Full Name', 'Student']);
      const email = getCellValue(row, ['Email ID', 'Email', 'Mail', 'Student Email']);
      const phone = getCellValue(row, ['Phone Number', 'Phone', 'Mobile', 'Mobile Number', 'Contact']);
      const academicYear = getCellValue(row, ['Academic Year', 'Year', 'Batch']);
      const section = getCellValue(row, ['Section', 'Class Section', 'Class']);
      const password = getCellValue(row, ['Initial Password', 'Password']);

      if (!rollNumber) rowErrors.push('Roll Number is required');
      if (!studentName) rowErrors.push('Student Name is required');
      if (!email || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) rowErrors.push('Valid Email ID is required');
      if (!phone || phone.length < 10) rowErrors.push('Valid 10-digit Phone Number is required');
      if (!academicYear) rowErrors.push('Academic Year is required (e.g. 2025-2026)');
      if (!section) rowErrors.push('Section is required');
      if (!password || password.length < 6) rowErrors.push('Initial Password is required (min 6 characters)');

      if (rowErrors.length > 0) {
        errors.push({ rowNumber: rowNum, errors: rowErrors, raw: row });
      } else {
        validRows.push({
          rollNumber,
          name: studentName,
          studentName,
          email,
          phoneNumber: phone,
          academicYear,
          section,
          initialPassword: password
        });
      }
    } else if (type === 'conferences') {
      const fullName = getCellValue(row, ['Conference Full Name', 'Full Name', 'Title']);
      const shortName = getCellValue(row, ['Conference Short Name', 'Short Name', 'Acronym']);
      const applicationLink = getCellValue(row, ['Application Link', 'Link', 'URL', 'Portal Link']);
      const deadline = getCellValue(row, ['Deadline', 'Last Date']);

      if (!fullName) rowErrors.push('Conference Full Name is required');
      if (!shortName) rowErrors.push('Conference Short Name is required');
      if (!applicationLink || !/^https?:\/\/.+/.test(applicationLink)) rowErrors.push('Valid Application URL starting with http:// or https:// is required');
      if (!deadline || isNaN(new Date(deadline).getTime())) rowErrors.push('Valid Deadline (YYYY-MM-DDTHH:MM) is required');

      if (rowErrors.length > 0) {
        errors.push({ rowNumber: rowNum, errors: rowErrors, raw: row });
      } else {
        validRows.push({
          fullName,
          shortName,
          applicationLink,
          deadline: new Date(deadline).toISOString()
        });
      }
    }
  });

  return { validRows, errors };
};

/**
 * Parses a Team Mapping Excel/CSV file supporting BOTH:
 * 1) Vertically merged S.No / Team no cells with 1 roll number per sub-row (including blank separator rows)
 * 2) Single-row comma / newline / semicolon / whitespace separated Roll Numbers
 * Preserves leading zeros cleanly as strings.
 */
export const parseTeamMappingExcel = (file) => {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();

    reader.onload = (e) => {
      try {
        const data = new Uint8Array(e.target.result);
        const workbook = XLSX.read(data, { type: 'array' });
        const sheetName = workbook.SheetNames[0];
        const sheet = workbook.Sheets[sheetName];
        if (!sheet || !sheet['!ref']) {
          reject(new Error('The uploaded spreadsheet is empty.'));
          return;
        }

        const range = XLSX.utils.decode_range(sheet['!ref']);
        const merges = sheet['!merges'] || [];

        // Build fast lookup map for merged cells so child cells inherit master cell value
        const mergeMasterText = new Map();
        const mergeGroupIdMap = new Map();
        merges.forEach((m, mIdx) => {
          const masterAddr = XLSX.utils.encode_cell({ r: m.s.r, c: m.s.c });
          const masterCell = sheet[masterAddr];
          const masterStr = masterCell
            ? String(masterCell.w !== undefined ? masterCell.w : (masterCell.v !== undefined ? masterCell.v : '')).trim()
            : '';
          for (let rr = m.s.r; rr <= m.e.r; rr += 1) {
            for (let cc = m.s.c; cc <= m.e.c; cc += 1) {
              const key = `${rr}:${cc}`;
              mergeMasterText.set(key, masterStr);
              mergeGroupIdMap.set(key, mIdx);
            }
          }
        });

        const getCellText = (r, c) => {
          const key = `${r}:${c}`;
          if (mergeMasterText.has(key)) {
            return mergeMasterText.get(key);
          }
          const addr = XLSX.utils.encode_cell({ r, c });
          const cell = sheet[addr];
          if (!cell) return '';
          if (cell.w !== undefined && cell.w !== null) return String(cell.w).trim();
          if (cell.v !== undefined && cell.v !== null) return String(cell.v).trim();
          return '';
        };

        const normHeader = (h) => String(h || '').trim().toLowerCase().replace(/[\s._-]+/g, '');
        const SERIAL_HEADERS = new Set(['sno', 'slno', 'serialnumber', 'serialno', 'srno', 'serial']);
        const TEAM_HEADERS = new Set(['teamno', 'teamname', 'team', 'teamcode', 'batch', 'teamid']);
        const ROLL_HEADERS = new Set(['rollnumber', 'rollnumbers', 'rollno', 'rollnos', 'rolls', 'members', 'studentrollnumbers']);

        // Locate header row (scan top 10 rows)
        let headerRowIdx = -1;
        let serialCol = -1;
        let teamCol = -1;
        let rollCol = -1;

        for (let r = range.s.r; r <= Math.min(range.e.r, range.s.r + 10); r += 1) {
          let foundTeam = -1;
          let foundRoll = -1;
          let foundSerial = -1;
          for (let c = range.s.c; c <= range.e.c; c += 1) {
            const nh = normHeader(getCellText(r, c));
            if (!nh) continue;
            if (SERIAL_HEADERS.has(nh) && foundSerial === -1) foundSerial = c;
            if (TEAM_HEADERS.has(nh) && foundTeam === -1) foundTeam = c;
            if (ROLL_HEADERS.has(nh) && foundRoll === -1) foundRoll = c;
          }
          if (foundTeam !== -1 && foundRoll !== -1) {
            headerRowIdx = r;
            serialCol = foundSerial;
            teamCol = foundTeam;
            rollCol = foundRoll;
            break;
          }
        }

        if (headerRowIdx === -1 || teamCol === -1 || rollCol === -1) {
          resolve({
            teams: [],
            errors: [
              'Missing required columns. Expected headers such as "S.No" (Serial Number), "Team no" (Team Name), and "RollNumber" (Roll Numbers).',
            ],
            rawRowCount: 0,
          });
          return;
        }

        const errors = [];
        const teamsOrdered = [];
        const teamBlockMap = new Map(); // blockKey -> team accumulator
        const seenTeamNames = new Map(); // normTeam -> first blockKey
        const seenRollToTeam = new Map(); // roll -> teamName
        let rawRowCount = 0;

        for (let r = headerRowIdx + 1; r <= range.e.r; r += 1) {
          const serialVal = serialCol !== -1 ? getCellText(r, serialCol) : '';
          const teamVal = getCellText(r, teamCol).replace(/\s+/g, ' ').trim();
          const rollRaw = getCellText(r, rollCol);

          // Skip completely blank rows
          if (!serialVal && !teamVal && !rollRaw) {
            continue;
          }
          rawRowCount += 1;

          const teamMergeId = mergeGroupIdMap.get(`${r}:${teamCol}`);
          const serialMergeId = serialCol !== -1 ? mergeGroupIdMap.get(`${r}:${serialCol}`) : undefined;

          if (!teamVal) {
            // Blank unmerged row without team name but with roll number is invalid
            if (rollRaw) {
              errors.push(`Row ${r + 1}: Missing Team Name for Roll Number "${rollRaw}".`);
            }
            continue;
          }

          const normTeam = teamVal.toLowerCase();
          // Determine whether this row is part of the same merged block or a separate row
          const blockKey =
            teamMergeId !== undefined
              ? `merge:${teamMergeId}`
              : serialMergeId !== undefined
              ? `smerge:${serialMergeId}:${normTeam}`
              : `row:${r}:${normTeam}`;

          if (!teamBlockMap.has(blockKey)) {
            if (seenTeamNames.has(normTeam)) {
              const prevBlock = teamBlockMap.get(seenTeamNames.get(normTeam));
              if (prevBlock && serialVal && prevBlock.serialNumber && serialVal !== prevBlock.serialNumber) {
                errors.push(`Duplicate Team Name "${teamVal}" found with conflicting Serial Numbers (${prevBlock.serialNumber} vs ${serialVal}).`);
              } else {
                errors.push(`Duplicate Team Name "${teamVal}" appears in multiple separate blocks (Row ${r + 1}).`);
              }
              continue;
            }

            const teamAcc = {
              serialNumber: serialVal || String(teamsOrdered.length + 1),
              teamName: teamVal,
              rollNumbers: [],
              rollSet: new Set(),
              rowNumber: r + 1,
            };
            teamBlockMap.set(blockKey, teamAcc);
            seenTeamNames.set(normTeam, blockKey);
            teamsOrdered.push(teamAcc);
          }

          const targetTeam = teamBlockMap.get(blockKey);
          if (!rollRaw) {
            // Empty sub-row inside a merged block (just like the 3rd row in the screenshot) -> ignore safely
            continue;
          }

          // Split cell on comma, semicolon, newline, pipe, or whitespace; preserve leading zeros
          const tokens = String(rollRaw)
            .split(/[\r\n,;|]+|\s+/)
            .map((t) => t.trim().toUpperCase())
            .filter(Boolean);

          for (const rollToken of tokens) {
            if (!/^[A-Z0-9_-]{2,30}$/i.test(rollToken)) {
              errors.push(`Row ${r + 1} (Team "${targetTeam.teamName}"): Invalid roll number "${rollToken}".`);
              continue;
            }
            if (seenRollToTeam.has(rollToken) && seenRollToTeam.get(rollToken) !== targetTeam.teamName) {
              errors.push(
                `Roll Number "${rollToken}" is assigned to multiple teams ("${seenRollToTeam.get(rollToken)}" and "${targetTeam.teamName}").`
              );
              continue;
            }
            if (!targetTeam.rollSet.has(rollToken)) {
              targetTeam.rollSet.add(rollToken);
              targetTeam.rollNumbers.push(rollToken);
              seenRollToTeam.set(rollToken, targetTeam.teamName);
            }
          }
        }

        // Verify every parsed team has at least 1 valid roll number
        const cleanTeams = [];
        for (const t of teamsOrdered) {
          if (t.rollNumbers.length === 0) {
            errors.push(`Team "${t.teamName}" (S.No ${t.serialNumber}) has no Roll Numbers listed.`);
          } else {
            cleanTeams.push({
              serialNumber: t.serialNumber,
              teamName: t.teamName,
              rollNumbers: t.rollNumbers,
            });
          }
        }

        resolve({
          teams: cleanTeams,
          errors,
          rawRowCount,
        });
      } catch (err) {
        reject(new Error('Failed to parse Excel file. Please upload a valid .xlsx, .xls, or .csv file.'));
      }
    };

    reader.onerror = () => reject(new Error('Error reading uploaded file.'));
    reader.readAsArrayBuffer(file);
  });
};

/**
 * Exports JSON data to an Excel file download
 */
export const exportToExcel = (data, filename = 'report.xlsx', sheetName = 'Report') => {
  if (!data || !data.length) return;
  const ws = XLSX.utils.json_to_sheet(data);
  const wb = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(wb, ws, sheetName);
  XLSX.writeFile(wb, filename);
};
