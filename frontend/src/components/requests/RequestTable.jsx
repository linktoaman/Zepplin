import { formatLeaveDates, requestPath } from '../../services/leaveApi.js';
import StatusTag from './StatusTag.jsx';

export default function RequestTable({ requests, onFollow }) {
  return (
    <div className="request-table-scroll" tabIndex={0} role="region" aria-label="Request history table">
      <table className="request-table" aria-labelledby="request-history-title">
        <thead>
          <tr>
            <th scope="col">Leave type</th>
            <th scope="col">Leave dates</th>
            <th scope="col">Status</th>
            <th scope="col">Action</th>
          </tr>
        </thead>
        <tbody>
          {requests.map((request) => (
            <tr key={request.id}>
              <th scope="row">{request.leave_type.label}</th>
              <td>{formatLeaveDates(request.start_date, request.end_date)}</td>
              <td><StatusTag status={request.status} /></td>
              <td>
                <a href={requestPath(request.id)} onClick={onFollow}
                  aria-label={`View ${request.leave_type.label} request ${request.id}`}>
                  View
                </a>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
