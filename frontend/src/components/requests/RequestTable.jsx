import { adminRequestPath } from '../../services/adminLeaveApi.js';
import { formatLeaveDates, requestPath } from '../../services/leaveApi.js';
import StatusTag from './StatusTag.jsx';

export default function RequestTable({ requests, onFollow, adminReview = false }) {
  const action = adminReview ? 'Review' : 'View';
  const detailPath = adminReview ? adminRequestPath : requestPath;
  const title = adminReview ? 'pending-title' : 'request-history-title';
  const region = adminReview ? 'Pending requests table' : 'Request history table';

  return (
    <div className="request-table-scroll" tabIndex={0} role="region" aria-label={region}>
      <table className="request-table" aria-labelledby={title}>
        <thead>
          <tr>
            <th scope="col">{adminReview ? 'Employee' : 'Leave type'}</th>
            <th scope="col">Leave dates</th>
            <th scope="col">Status</th>
            <th scope="col">Action</th>
          </tr>
        </thead>
        <tbody>
          {requests.map((request) => {
            const label = adminReview ? request.employee.display_name : request.leave_type.label;
            return (
              <tr key={request.id}>
                <th scope="row">{label}</th>
                <td>{formatLeaveDates(request.start_date, request.end_date)}</td>
                <td><StatusTag status={request.status} /></td>
                <td>
                  <a href={detailPath(request.id)} onClick={onFollow}
                    aria-label={`${action} ${label} request ${request.id}`}>
                    {action}
                  </a>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
